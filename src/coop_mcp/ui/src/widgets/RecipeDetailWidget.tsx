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
  Toast,
  ToastProvider,
  Toaster,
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
    scalable?: boolean;
    original_text?: string;
    postPreparation?: string;
    prePreparation?: string;
    checked?: boolean;
  }>;
}

export function RecipeDetailWidget() {
  const [recipe, setRecipe] = useState<Recipe | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [originalServings, setOriginalServings] = useState(4);
  const [currentServings, setCurrentServings] = useState(4);
  const [scaledGroupsCache, setScaledGroupsCache] = useState<Map<number, ScaledIngredientGroup[]>>(new Map());

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const recipeId = params.get('recipe_id');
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
        window.skybridge.onMessage(handler);
        window.skybridge.send(message);
      });
    }
    throw new Error('No skybridge connection');
  };

  const scaleRecipe = async (servings: number) => {
    if (!recipe) return;

    setLoading(true);
    try {
      const result = await callTool('scale_recipe', { recipe_id: recipe.id, servings });
      if (result?.scaled_ingredient_groups) {
        const cache = new Map(scaledGroupsCache);
        cache.set(result.target_servings, result.scaled_ingredient_groups);
        setScaledGroupsCache(cache);
        setCurrentServings(result.target_servings);
        setOriginalServings(result.original_servings);
        showToast(`Portioner ändrade till ${result.target_servings}`);
      }
    } catch (err) {
      showToast('Kunde inte skala receptet', 'error');
    } finally {
      setLoading(false);
    }
  };

  const changePortions = (delta: number) => {
    const newServings = currentServings + delta;
    if (newServings < 1) return;

    if (scaledGroupsCache.has(newServings)) {
      setCurrentServings(newServings);
      showToast(`Portioner ändrade till ${newServings}`);
    } else {
      scaleRecipe(newServings);
    }
  };

  const showToast = (message: string, type: 'success' | 'error' = 'success') => {
    // Toast will be shown via state in a real implementation
    console.log(`${type}: ${message}`);
  };

  const groupsToShow = scaledGroupsCache.get(currentServings) || recipe?.ingredient_groups || [];

  const formatQuantity = (value: number | undefined, unit?: string, prefix?: string) => {
    if (value === undefined || value === null) return '';
    if (Number.isInteger(value)) return `${prefix || ''}${value}${unit ? ` ${unit}` : ''}`;

    const fractions: Record<number, string> = {
      0.125: '1/8', 0.25: '1/4', 0.333: '1/3', 0.5: '1/2',
      0.666: '2/3', 0.75: '3/4', 0.875: '7/8',
    };

    for (const [decimal, fraction] of Object.entries(fractions)) {
      if (Math.abs(value - decimal) < 0.01) return `${prefix || ''}${fraction}${unit ? ` ${unit}` : ''}`;
    }

    const whole = Math.floor(value);
    const remainder = value - whole;
    for (const [decimal, fraction] of Object.entries(fractions)) {
      if (Math.abs(remainder - decimal) < 0.01 && whole > 0) {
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
            <div className="skeleton-text" style={{ width: '60%' }} />
            <div className="skeleton-text" style={{ width: '100%' }} />
          </div>
          <div className="section mt-8">
            <div className="skeleton-title" style={{ width: '30%', borderBottom: '2px solid var(--color-primary)', paddingBottom: '8px', marginBottom: '16px' }} />
            <div className="skeleton-text" style={{ width: '100%' }} />
            <div className="skeleton-text" style={{ width: '80%' }} />
            <div className="skeleton-text" style={{ width: '60%' }} />
          </div>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="widget-container">
        <div className="recipe-detail error-state">
          <Icon name="alert-circle" size={48} className="text-muted" style={{ opacity: 0.6, marginBottom: '16px' }} />
          <Text as="h2" weight="medium" size="lg" color="primary" className="mb-2">
            Kunde inte ladda recept
          </Text>
          <Text size="sm" color="secondary" className="mb-4">
            {error}
          </Text>
          <Button onClick={() => window.location.reload()}>Försök igen</Button>
        </div>
      </div>
    );
  }

  if (!recipe) return null;

  return (
    <div className="widget-container">
      <ToastProvider>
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
              {recipe.cook_time && (
                <Flex gap="1" className="recipe-detail-meta-item">
                  <Icon name="clock" size={16} />
                  <Text size="sm" color="secondary">{recipe.cook_time} min tillagning</Text>
                </Flex>
              )}
              {recipe.prep_time && (
                <Flex gap="1" className="recipe-detail-meta-item">
                  <Icon name="clock" size={16} />
                  <Text size="sm" color="secondary">{recipe.prep_time} min förberedelse</Text>
                </Flex>
              )}
              {recipe.total_time && (
                <Flex gap="1" className="recipe-detail-meta-item">
                  <Icon name="clock" size={16} />
                  <Text size="sm" color="secondary">{recipe.total_time} min totalt</Text>
                </Flex>
              )}
              {recipe.servings && (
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
                size="icon"
                className="portion-btn"
                onClick={() => changePortions(-1)}
                disabled={currentServings <= 1}
                aria-label="Minska portioner"
              >
                <Icon name="minus" size={20} />
              </Button>
              <Text className="portion-value" weight="semibold" size="lg">{currentServings}</Text>
              <Button
                variant="ghost"
                size="icon"
                className="portion-btn"
                onClick={() => changePortions(1)}
                aria-label="Öka portioner"
              >
                <Icon name="plus" size={20} />
              </Button>
              <Text size="sm" color="muted" style={{ marginLeft: '8px' }}>portioner</Text>
            </div>
          </header>

          {recipe.description && (
            <section className="section">
              <CardTitle className="recipe-detail-section-title">Beskrivning</CardTitle>
              <CardDescription style={{ color: 'var(--color-text-secondary)', lineHeight: 'var(--line-height-relaxed)' }}>
                {recipe.description}
              </CardDescription>
            </section>
          )}

          {groupsToShow.length > 0 && (
            <section className="section">
              <Flex justify="between" items="center" className="mb-4">
                <CardTitle className="recipe-detail-section-title" style={{ margin: 0 }}>Ingredienser</CardTitle>
                <div className="portion-selector">
                  <Button
                    variant="ghost"
                    size="icon"
                    className="portion-btn"
                    onClick={() => changePortions(-1)}
                    disabled={currentServings <= 1}
                    aria-label="Minska portioner"
                  >
                    <Icon name="minus" size={20} />
                  </Button>
                  <Text className="portion-value" weight="semibold" size="lg">{currentServings}</Text>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="portion-btn"
                    onClick={() => changePortions(1)}
                    aria-label="Öka portioner"
                  >
                    <Icon name="plus" size={20} />
                  </Button>
                  <Text size="sm" color="muted" style={{ marginLeft: '8px' }}>portioner</Text>
                </div>
              </Flex>

              <div id="ingredientsContainer">
                {groupsToShow.map((group, groupIdx) => (
                  <div key={groupIdx} className="ingredient-group">
                    {group.name && (
                      <Text className="ingredient-group-title" weight="semibold" size="sm" color="secondary">
                        {group.name}
                      </Text>
                    )}
                    <ul className="ingredient-list">
                      {group.ingredients.map((ing, idx) => (
                        <li key={`${groupIdx}-${idx}`} className="ingredient-item">
                          <div className="ingredient-info">
                            <Text className="ingredient-name" weight="medium" size="sm">{ing.name}</Text>
                            {ing.scaled_quantity_text && (
                              <Text className="ingredient-quantity" size="sm" color="secondary">
                                {ing.scaled_quantity_text}
                              </Text>
                            )}
                            {(!ing.scaled_quantity_text && ing.quantity_min !== undefined) && (
                              <Text className="ingredient-quantity" size="sm" color="secondary">
                                {formatQuantity(ing.quantity_min, ing.unit, ing.prefix)}
                              </Text>
                            )}
                            {ing.postPreparation && (
                              <Text className="ingredient-preparation" size="xs" color="muted">
                                {ing.postPreparation}
                              </Text>
                            )}
                            {ing.prePreparation && (
                              <Text className="ingredient-preparation" size="xs" color="muted">
                                {ing.prePreparation}
                              </Text>
                            )}
                          </div>
                        </li>
                      ))}
                    </ul>
                  </div>
                ))}
              </div>
            </section>
          )}

          {recipe.instructions && recipe.instructions.length > 0 && (
            <section className="section">
              <CardTitle className="recipe-detail-section-title">Tillagning</CardTitle>
              <ol className="instruction-list">
                {recipe.instructions.map((step, idx) => (
                  <li key={idx} className="instruction-item">
                    <span className="instruction-number">{idx + 1}</span>
                    <Text className="instruction-content" size="base" lineHeight="relaxed">
                      {step}
                    </Text>
                  </li>
                ))}
              </ol>
            </section>
          )}

          {recipe.nutrition && (
            <section className="section">
              <CardTitle className="recipe-detail-section-title">Näringsvärden (per portion)</CardTitle>
              <Flex gap="4" className="nutrition-grid">
                {[
                  { key: 'protein_gram', label: 'Protein', unit: 'g' },
                  { key: 'carb_gram', label: 'Kolhydrater', unit: 'g' },
                  { key: 'fat_gram', label: 'Fett', unit: 'g' },
                ].map(item => (
                  <Card key={item.key} className="nutrition-item">
                    <Text className="nutrition-label" size="xs" weight="medium" color="muted">
                      {item.label}
                    </Text>
                    {recipe.nutrition[item.key] !== null && recipe.nutrition[item.key] !== undefined ? (
                      <>
                        <Text className="nutrition-value" weight="bold" size="2xl">
                          {recipe.nutrition[item.key].toFixed(1)}
                          <Text className="nutrition-unit" size="sm" weight="normal" color="secondary">
                            {item.unit}
                          </Text>
                        </Text>
                      </>
                    ) : (
                      <Text className="nutrition-value nutrition-not-available">Ej tillgängligt</Text>
                    )}
                  </Card>
                ))}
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
        </div>
        <Toaster />
      </ToastProvider>
    </div>
  );
}