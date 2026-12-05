import { useState, useEffect } from 'react';
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  CardDescription,
  Button,
  Badge,
  Flex,
  Text,
  Icon,
  Alert,
  Separator,
} from '@openai/apps-sdk-ui';

interface Recipe {
  id: number | string;
  name: string;
  description?: string;
  url?: string;
  image?: string;
  rating?: number;
  servings?: number;
  categories?: string[];
  cook_time?: number;
  prep_time?: number;
  total_time?: number;
  oven_temp?: number;
  ingredients?: any[];
  ingredient_groups?: Array<{ name: string; ingredients: any[] }>;
  instructions?: string[];
  nutrition?: {
    protein_gram?: number;
    carb_gram?: number;
    fat_gram?: number;
  };
}

interface ScaledIngredientGroup {
  name: string;
  ingredients: Array<{
    name: string;
    quantity_min?: number;
    quantity_max?: number;
    unit?: string;
    prefix?: string;
    scaled_quantity_text?: string;
  }>;
}

export function RecipeDetailWidget() {
  const [recipe, setRecipe] = useState<Recipe | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [originalServings, setOriginalServings] = useState(4);
  const [currentServings, setCurrentServings] = useState(4);
  const [scaledGroupsCache, setScaledGroupsCache] = useState<Map<number, ScaledIngredientGroup[]>>(new Map());
  const [alert, setAlert] = useState<{ message: string; type: 'success' | 'error' } | null>(null);

  const callTool = async (name: string, args: any): Promise<any> => {
    if (window.skybridge) {
      return new Promise((resolve, reject) => {
        const id = Math.random().toString(36).substr(2, 9);
        const message = {
          jsonrpc: '2.0',
          id,
          method: 'tools/call',
          params: { name, arguments: args },
        };

        const handler = (msg: any) => {
          if (msg.id === id) {
            window.skybridge?.onMessage(handler);
            if (msg.error) reject(new Error(msg.error.message));
            else resolve(msg.result);
          }
        };
        window.skybridge?.onMessage(handler);
        window.skybridge?.send(message);
      });
    }
    throw new Error('No skybridge connection');
  };

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const recipeId = params.get('recipe_id');

    const loadRecipe = async (recipeId: number) => {
      setLoading(true);
      setError(null);

      try {
        const result = await callTool('get_recipe', { recipe_id: recipeId });
        if (result) {
          setRecipe(result);
          setOriginalServings(result.servings || 4);
          setCurrentServings(result.servings || 4);

          // Cache scaled ingredient groups if available
          if (result.scaled_ingredient_groups && result.target_servings) {
            const cache = new Map(scaledGroupsCache);
            cache.set(result.target_servings, result.scaled_ingredient_groups);
            setScaledGroupsCache(cache);
          }
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Kunde inte ladda receptet');
      } finally {
        setLoading(false);
      }
    };

    if (recipeId) {
      loadRecipe(parseInt(recipeId, 10));
    } else {
      setError('Ingen recept-ID angiven');
      setLoading(false);
    }

    // Listen for skybridge tool calls
    if (window.skybridge) {
      window.skybridge.onMessage((message: any) => {
        if (message.method === 'tools/call' && message.params?.name === 'get_recipe') {
          const args = message.params.arguments || {};
          if (args.recipe_id) {
            loadRecipe(args.recipe_id);
          }
        }
      });
    }
  }, []);

  const scaleRecipe = async (servings: number) => {
    if (!recipe) return;

    setLoading(true);
    try {
      const result = await callTool('scale_recipe', { recipe_id: recipe.id, servings });
      if (result?.scaled_ingredient_groups) {
        const cache = new Map(scaledGroupsCache);
        cache.set(result.target_servings, result.scaled_ingredient_groups);
        setScaledGroupsCache(cache);
        setCurrentServings(servings);
        showToast(`Portioner ändrade till ${result.target_servings}`);
      }
    } catch (err) {
      showToast('Kunde inte skala receptet', 'error');
    } finally {
      setLoading(false);
    }
  };

  const handleServingChange = (newServings: number) => {
    if (scaledGroupsCache.has(newServings)) {
      setCurrentServings(newServings);
      showToast(`Portioner ändrade till ${newServings}`);
    } else {
      scaleRecipe(newServings);
    }
  };

  const showToast = (message: string, type: 'success' | 'error' = 'success') => {
    setAlert({ message, type });
    setTimeout(() => setAlert(null), 3000);
  };

  const groupsToShow = scaledGroupsCache.get(currentServings) || recipe?.ingredient_groups || [];

  const formatQuantity = (value: number | undefined, unit?: string, prefix?: string) => {
    if (value === undefined || value === null) return '';
    if (Number.isInteger(value)) return `${prefix || ''}${value}${unit ? ` ${unit}` : ''}`;

    const fractions: Record<string, string> = {
      '0.125': '1/8', '0.25': '1/4', '0.333': '1/3', '0.5': '1/2',
      '0.666': '2/3', '0.75': '3/4', '0.875': '7/8',
    };

    for (const [decimal, fraction] of Object.entries(fractions)) {
      const dec = parseFloat(decimal);
      if (Math.abs(value - dec) < 0.01) return `${prefix || ''}${fraction}${unit ? ` ${unit}` : ''}`;
    }

    const whole = Math.floor(value);
    const remainder = value - whole;
    for (const [decimal, fraction] of Object.entries(fractions)) {
      const dec = parseFloat(decimal);
      if (Math.abs(remainder - dec) < 0.01 && whole > 0) {
        return `${prefix || ''}${whole} ${fraction}${unit ? ` ${unit}` : ''}`;
      }
    }

    return `${prefix || ''}${value.toFixed(1).replace('.', ',')}${unit ? ` ${unit}` : ''}`;
  };

  if (loading && !recipe) {
    return (
      <div className="widget-container">
        <div className="recipe-detail">
          <div className="skeleton-image" />
          <div className="skeleton-title" style={{ width: '60%' }} />
          <Flex gap="4" className="flex-wrap text-sm text-secondary">
            <div className="skeleton-text" style={{ width: '120px' }} />
            <div className="skeleton-text" style={{ width: '100px' }} />
            <div className="skeleton-text" style={{ width: '100px' }} />
          </Flex>
          <div className="section mt-8">
            <div className="skeleton-title" style={{ width: '30%', borderBottom: '2px solid var(--color-primary)', paddingBottom: '8px', marginBottom: '16px' }} />
            <div className="skeleton-text" style={{ width: '80%' }} />
            <div className="skeleton-text" style={{ width: '60%' }} />
            <div className="skeleton-text" style={{ width: '100%' }} />
            <div className="skeleton-text" style={{ width: '70%' }} />
          </div>
          <div className="section mt-8">
            <div className="skeleton-title" style={{ width: '30%', borderBottom: '2px solid var(--color-primary)', paddingBottom: '8px', marginBottom: '16px' }} />
            <div className="skeleton-text" style={{ width: '80%' }} />
            <div className="skeleton-text" style={{ width: '100%' }} />
            <div className="skeleton-text" style={{ width: '70%' }} />
          </div>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="widget-container">
        <Alert variant="destructive" title="Fel" description={error} className="mb-4" />
      </div>
    );
  }

  if (!recipe) return null;

  return (
    <div className="widget-container">
      <div className="recipe-detail">
        <header className="recipe-header">
          <img
            className="recipe-detail-image"
            src={recipe.image || 'data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHdpZHRoPSI4MDAiIGhlaWdodD0iNDUwIiB2aWV3Qm94PSIwIDAgODAwIDQ1MCI+PHJlY3Qgd2lkdGg9IjgwMCIgaGVpZ2h0PSI0NTAiIGZpbGw9IiNGMUQ1QUQiLz48dGV4dCB4PSI0MDAiIHk9IjIyNSIgZm9udC1mYW1pbHk9InNhbnMtc2VyaWYiIGZvbnQtc2l6ZT0iMjQiIGZpbGw9IiM4QTg0N0UiIHRleHQtYW5jaG9yPSJtaWRkbGUiIGRvbWluYW50LWJhc2VsaW5lPSJtaWRkbGUiPkJpbGRlcmJpZGVuPC90ZXh0Pjwvc3ZnPg=='}
            alt={recipe.name}
            loading="lazy"
          />
          <CardTitle className="recipe-detail-title">{recipe.name}</CardTitle>
          <Flex gap="4" className="flex-wrap recipe-detail-meta">
            {recipe.rating !== undefined && recipe.rating !== null && (
              <Flex gap="1" className="recipe-detail-meta-item">
                <Icon name="star" size={16} fill="currentColor" />
                <Text size="sm" color="secondary">{recipe.rating.toFixed(1)}</Text>
              </Flex>
            )}
            {recipe.total_time !== undefined && recipe.total_time !== null && (
              <Flex gap="1" className="recipe-detail-meta-item">
                <Icon name="clock" size={16} />
                <Text size="sm" color="secondary">{recipe.total_time} min</Text>
              </Flex>
            )}
            {recipe.servings !== undefined && recipe.servings !== null && (
              <Flex gap="1" className="recipe-detail-meta-item">
                <Icon name="users" size={16} />
                <Text size="sm" color="secondary">{recipe.servings} portioner</Text>
              </Flex>
            )}
            {recipe.categories && recipe.categories.length > 0 && (
              <Badge variant="neutral" className="recipe-detail-meta-item">
                {recipe.categories.join(', ')}
              </Badge>
            )}
          </Flex>

          <div className="portion-selector" style={{ marginTop: '16px' }}>
            <Button
              variant="ghost"
              className="portion-btn"
              onClick={() => handleServingChange(Math.max(1, currentServings - 1))}
              disabled={currentServings <= 1 || loading}
              aria-label="Minska portioner"
            >
              <Icon name="minus" size={18} />
            </Button>
            <span className="portion-display">{currentServings} portioner</span>
            <Button
              variant="ghost"
              className="portion-btn"
              onClick={() => handleServingChange(currentServings + 1)}
              disabled={loading}
              aria-label="Öka portioner"
            >
              <Icon name="plus" size={18} />
            </Button>
          </div>
        </header>

        <section className="section">
          <CardTitle className="section-title">Ingredienser</CardTitle>
          {groupsToShow.map((group, groupIndex) => (
            <div key={groupIndex} className="ingredient-group">
              <h4 className="ingredient-group-title">{group.name}</h4>
              <ul className="ingredient-list">
                {group.ingredients.map((ing: any, ingIndex: number) => (
                  <li key={ingIndex} className="ingredient-item">
                    <span className="ingredient-name">{ing.name}</span>
                    {ing.scaled_quantity_text ? (
                      <span className="ingredient-quantity">{ing.scaled_quantity_text}</span>
                    ) : (
                      <span className="ingredient-quantity">
                        {formatQuantity(ing.quantity_min, ing.unit, ing.prefix)}
                        {ing.quantity_max && ing.quantity_max !== ing.quantity_min
                          ? ` - ${formatQuantity(ing.quantity_max, ing.unit)}`
                          : ''}
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </section>

        {recipe.instructions && recipe.instructions.length > 0 && (
          <section className="section">
            <CardTitle className="section-title">Instruktioner</CardTitle>
            <ol className="instructions-list">
              {recipe.instructions.map((step, idx) => (
                <li key={idx} className="instruction-step">
                  <span className="step-number">{idx + 1}</span>
                  <Text className="step-text">{step}</Text>
                </li>
              ))}
            </ol>
          </section>
        )}

        {recipe.nutrition && (
          <section className="section">
            <CardTitle className="section-title">Näringsvärden (per portion)</CardTitle>
            <Flex gap="4" className="nutrition-grid">
              {[
                { key: 'protein_gram', label: 'Protein', unit: 'g' },
                { key: 'carb_gram', label: 'Kolhydrater', unit: 'g' },
                { key: 'fat_gram', label: 'Fett', unit: 'g' },
              ].map(item => {
                const nutrition = recipe?.nutrition;
                const value = nutrition ? (nutrition as any)[item.key] : undefined;
                return (
                  <Card key={item.key} className="nutrition-item">
                    <Text className="nutrition-label" size="xs" weight="medium" color="muted">
                      {item.label}
                    </Text>
                    {value !== null && value !== undefined ? (
                      <>
                        <Text className="nutrition-value" weight="bold" size="2xl">
                          {value.toFixed(1)}
                          <Text className="nutrition-unit" size="sm" weight="normal" color="secondary">
                            {item.unit}
                          </Text>
                        </Text>
                      </>
                    ) : (
                      <Text className="nutrition-value nutrition-not-available">Ej tillgängligt</Text>
                    )}
                  </Card>
                );
              })}
            </Flex>
          </section>
        )}

        <Flex gap="3" className="recipe-actions">
          {recipe.url && (
            <Button asChild>
              <a href={recipe.url} target="_blank" rel="noopener noreferrer">
                <Flex gap="2" items="center">
                  <Icon name="external-link" size={18} />
                  <Text>Visa på Coop.se</Text>
                </Flex>
              </a>
            </Button>
          )}
          <Button variant="secondary" onClick={async () => {
            if (recipe.url) {
              try {
                if (navigator.share) {
                  await navigator.share({ title: recipe.name, url: recipe.url });
                } else {
                  await navigator.clipboard.writeText(recipe.url);
                  showToast('Länk kopierad');
                }
              } catch (e) {
                if ((e as Error).name !== 'AbortError') showToast('Kunde inte dela', 'error');
              }
            }
          }}>
            <Flex gap="2" items="center">
              <Icon name="share-2" size={18} />
              <Text>Dela</Text>
            </Flex>
          </Button>
        </Flex>
        {alert && (
          <Alert variant={alert.type === 'error' ? 'destructive' : 'success'} description={alert.message} className="fixed bottom-4 right-4 max-w-sm z-50" />
        )}
      </div>
    </div>
  );
}