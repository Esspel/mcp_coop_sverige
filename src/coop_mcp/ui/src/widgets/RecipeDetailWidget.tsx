import { useState, useEffect, useCallback } from 'react';
import {
  Button,
  Badge,
  Icon,
  Alert,
  Card,
  CardHeader,
  CardTitle,
  CardDescription,
  CardContent,
  Flex,
  Text,
  Separator,
} from '../lib/apps-sdk-ui';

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

interface RecipeDetailArgs {
  recipe_id?: number | string;
  servings?: number;
}

interface RecipeDetailResult extends Recipe {
  scaled_ingredient_groups?: ScaledIngredientGroup[];
  target_servings?: number;
}

interface RecipeDetailWidgetProps {
  initialArgs?: RecipeDetailArgs;
  initialResult?: RecipeDetailResult;
}

export function RecipeDetailWidget({ initialArgs, initialResult }: RecipeDetailWidgetProps) {
  const [recipe, setRecipe] = useState<Recipe | null>(initialResult ?? null);
  const [loading, setLoading] = useState(!initialResult);
  const [error, setError] = useState<string | null>(null);
  const [currentServings, setCurrentServings] = useState(initialResult?.servings ?? 4);
  const [originalServings, setOriginalServings] = useState(initialResult?.servings ?? 4);
  const [scaledGroupsCache, setScaledGroupsCache] = useState<Map<number, ScaledIngredientGroup[]>>(new Map());

  // Initialize from initialResult
  useEffect(() => {
    if (initialResult) {
      setRecipe(initialResult);
      setCurrentServings(initialResult.servings ?? 4);
      setOriginalServings(initialResult.servings ?? 4);

      // Cache scaled ingredient groups if available
      if (initialResult.scaled_ingredient_groups && initialResult.target_servings) {
        const cache = new Map(scaledGroupsCache);
        cache.set(initialResult.target_servings, initialResult.scaled_ingredient_groups);
        setScaledGroupsCache(cache);
      }
    }
  }, [initialResult]);

  const scaleRecipe = useCallback(async (servings: number) => {
    // The host handles the actual tool call. We just update our local state.
    // The host will send a new tool-result notification with scaled data.
    setCurrentServings(servings);
  }, []);

  const handleServingChange = (servings: number) => {
    if (servings < 1) return;
    scaleRecipe(servings);
  };

  // Format quantity with fractions for better display
  const formatQuantity = (value: number, unit?: string, prefix?: string) => {
    const fractions: Record<string, string> = {
      '0.125': '⅛', '0.25': '¼', '0.333': '⅓', '0.375': '⅜',
      '0.5': '½', '0.625': '⅝', '0.666': '⅔', '0.75': '¾', '0.875': '⅞',
    };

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
            <div className="skeleton-text" style={{ width: '60%' }} />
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
        <Alert color="danger" variant="soft" title="Fel" description={error} className="mb-4" />
      </div>
    );
  }

  if (!recipe) return null;

  // Get scaled ingredient groups if available for current servings
  const scaledGroups = scaledGroupsCache.get(currentServings);
  const groupsToShow = scaledGroups || recipe.ingredient_groups || (recipe.ingredients ? [{ name: 'Ingredienser', ingredients: recipe.ingredients }] : []);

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
                <Icon name="star" size={16} className="text-warning" />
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
              <Badge variant="soft" color="secondary" className="recipe-detail-meta-item">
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

        {recipe.ingredients && recipe.ingredients.length > 0 && (
          <section className="section">
            <CardTitle className="section-title">Ingredienser</CardTitle>
            {groupsToShow.map((group, groupIndex) => (
              <div key={groupIndex} className="ingredient-group">
                {group.name && groupsToShow.length > 1 && (
                  <Text weight="semibold" size="sm" color="primary" style={{ marginBottom: '8px', marginTop: groupIndex > 0 ? '16px' : 0 }}>
                    {group.name}
                  </Text>
                )}
                <ul className="ingredient-list">
                  {group.ingredients.map((ingredient: any, ingIndex: number) => (
                    <li key={ingIndex} className="ingredient-item">
                      <Text size="sm">
                        {ingredient.scaled_quantity_text
                          ? ingredient.scaled_quantity_text
                          : formatQuantity(
                              ingredient.quantity_min ?? ingredient.quantity ?? 0,
                              ingredient.unit,
                              ingredient.prefix
                            )}
                        {' '}
                        {ingredient.name}
                      </Text>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </section>
        )}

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
              {recipe.nutrition.protein_gram !== undefined && (
                <Card className="nutrition-card">
                  <CardContent className="p-4 text-center">
                    <Text weight="bold" size="xl" color="primary">{recipe.nutrition.protein_gram}g</Text>
                    <Text size="xs" color="secondary">Protein</Text>
                  </CardContent>
                </Card>
              )}
              {recipe.nutrition.carb_gram !== undefined && (
                <Card className="nutrition-card">
                  <CardContent className="p-4 text-center">
                    <Text weight="bold" size="xl" color="primary">{recipe.nutrition.carb_gram}g</Text>
                    <Text size="xs" color="secondary">Kolhydrater</Text>
                  </CardContent>
                </Card>
              )}
              {recipe.nutrition.fat_gram !== undefined && (
                <Card className="nutrition-card">
                  <CardContent className="p-4 text-center">
                    <Text weight="bold" size="xl" color="primary">{recipe.nutrition.fat_gram}g</Text>
                    <Text size="xs" color="secondary">Fett</Text>
                  </CardContent>
                </Card>
              )}
            </Flex>
          </section>
        )}
      </div>
    </div>
  );
}