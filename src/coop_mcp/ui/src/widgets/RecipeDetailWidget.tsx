import { useState, useEffect, useCallback } from 'react';
import {
  Button,
  Badge,
  Icon,
  Alert,
  Card,
  CardHeader,
  CardTitle,
  CardContent,
  Flex,
  Text,
  Separator,
  Input,
  Skeleton,
  SkeletonText,
} from '../lib/apps-sdk-ui';
import { useMcpTool } from '../hooks/useMcpTool';

/**
 * Coop's 6 SEO/GEO themes - maps recipe categories to theme classes
 * These themes are applied to recipe detail view for visual differentiation
 */
export function getRecipeTheme(categories: string[] | undefined): string {
  if (!categories || categories.length === 0) return 'recipe-theme-middag';

  const themeMap: Record<string, string> = {
    'Middag': 'recipe-theme-middag',
    'Frukost': 'recipe-theme-frukost',
    'Brunch': 'recipe-theme-frukost',
    'Efterrätt': 'recipe-theme-efterratt',
    'Fika': 'recipe-theme-fika',
    'Vegetariskt': 'recipe-theme-vegetariskt',
    'Veganskt': 'recipe-theme-vegetariskt',
    'Snabb': 'recipe-theme-snabb',
    'Enkel': 'recipe-theme-snabb',
  };

  for (const cat of categories) {
    if (themeMap[cat]) {
      return themeMap[cat];
    }
  }

  return 'recipe-theme-middag';
}

interface Recipe {
  id: number | string;
  recipe_id?: number | string;
  name: string;
  description?: string;
  url?: string;
  image?: string;
  image_url?: string;
  imageUrl?: string;
  rating?: number;
  difficulty?: string;
  servings?: number | string;
  categories?: string[];
  cook_time?: number | string;
  cooking_time_minutes?: number;
  prep_time?: number | string;
  total_time?: number | string;
  oven_temp?: number;
  ingredients?: any[];
  ingredient_groups?: Array<{ name: string; ingredients: any[] }>;
  instructions?: string[];
  nutrition?: {
    protein_gram?: number;
    carb_gram?: number;
    fat_gram?: number;
    calories_per_serving?: number;
  };
  calories_per_serving?: number;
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
  const { callTool, loading, lastError, isConnected } = useMcpTool();
  const [error, setError] = useState<string | null>(null);
  const [recipe, setRecipe] = useState<RecipeDetailResult | null>(null);
  const [currentServings, setCurrentServings] = useState<number | string>(initialArgs?.servings || 0);
  const [originalServings, setOriginalServings] = useState<number | string>(0);
  const [isScaled, setIsScaled] = useState(false);
  const [scalingInProgress, setScalingInProgress] = useState(false);

  useEffect(() => {
    if (!isConnected) {
      setError('Not connected to MCP host');
      return;
    }
    setError(null);

    if (initialResult) {
      setRecipe(initialResult);
      if (initialResult.servings) {
        setCurrentServings(initialResult.servings);
        setOriginalServings(initialResult.servings);
      }
      if (initialResult.scaled_ingredient_groups) {
        setIsScaled(true);
      }
      return;
    }

    if (initialArgs?.recipe_id) {
      fetchRecipe(initialArgs.recipe_id);
    }
  }, [initialArgs?.recipe_id, initialArgs?.servings, isConnected]);

  const fetchRecipe = useCallback(async (recipeId: number | string) => {
    setError(null);
    try {
      const result = await callTool<RecipeDetailResult>('get_recipe', { recipe_id: recipeId });
      if (result.isError) {
        setError(result.error || 'Failed to fetch recipe');
        return;
      }
      if (result.data) {
        setRecipe(result.data);
        if (result.data.servings) {
          setCurrentServings(result.data.servings);
          setOriginalServings(result.data.servings);
        }
        if (result.data.scaled_ingredient_groups) {
          setIsScaled(true);
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to fetch recipe');
    }
  }, [callTool]);

  const handleScale = useCallback(async (servings: number) => {
    if (!recipe || scalingInProgress) return;
    // External recipe_id (8899769), not the internal id — detail is by external id.
    const scaleId = recipe.recipe_id ?? (recipe as { external_id?: number | string }).external_id ?? recipe.id;
    if (!scaleId) return;

    setScalingInProgress(true);
    setError(null);

    try {
      const result = await callTool<RecipeDetailResult>('scale_recipe', { recipe_id: scaleId, servings });
      if (result.isError) {
        setError(result.error || 'Failed to scale recipe');
        // Revert on error
        setCurrentServings(originalServings);
        return;
      }
      if (result.data) {
        // Merge, don't replace: scale result carries only servings/groups;
        // name/image/instructions/nutrition from the detail must survive.
        setRecipe((prev) => (prev ? { ...prev, ...result.data } : result.data));
        setCurrentServings(servings);
        setIsScaled(true);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to scale recipe');
      setCurrentServings(originalServings);
    } finally {
      setScalingInProgress(false);
    }
  }, [recipe, originalServings, scalingInProgress, callTool]);

  const formatTime = (minutes?: number | string) => {
    if (!minutes) return '—';
    if (typeof minutes === 'string') return minutes;
    const h = Math.floor(minutes / 60);
    const m = minutes % 60;
    return h > 0 ? `${h}h ${m}min` : `${m}min`;
  };

  const formatQuantity = (ing: any) => {
    if (ing.scaled_quantity_text) return ing.scaled_quantity_text;
    if (ing.quantity_min !== undefined && ing.quantity_min !== null && ing.quantity_max !== undefined && ing.quantity_max !== null) {
      if (ing.quantity_min === ing.quantity_max) {
        return `${ing.quantity_min}${ing.unit ? ` ${ing.unit}` : ''}`;
      }
      return `${ing.quantity_min}–${ing.quantity_max}${ing.unit ? ` ${ing.unit}` : ''}`;
    }
    if (ing.quantity_min !== undefined && ing.quantity_min !== null) {
      return `${ing.quantity_min}${ing.unit ? ` ${ing.unit}` : ''}`;
    }
    return 'enligt originalreceptet';
  };

  const renderIngredient = (ing: any) => (
    <Flex align="center" gap="2" key={ing.key || ing.name} className="py-1">
      <Text size="sm" color="primary" className="flex-1">
        {ing.prefix ? `${ing.prefix} ` : ''}{ing.name}
        {ing.original_text && ing.original_text !== ing.name && ing.quantity_min == null && (
          <Text size="xs" color="secondary"> — {ing.original_text}</Text>
        )}
      </Text>
      <Text size="sm" weight="medium" color="primary" className="shrink-0 text-right">
        {formatQuantity(ing)}
      </Text>
    </Flex>
  );

  const renderIngredientGroup = (group: { name: string; ingredients: any[] }, index: number) => (
    <div key={index} className="mb-4">
      {group.name && (
        <Text size="sm" weight="bold" color="secondary" className="mb-2 uppercase tracking-wide">
          {group.name}
        </Text>
      )}
      <Flex direction="column" gap="1">
        {group.ingredients.map((ing, i) => renderIngredient({ ...ing, key: i }))}
      </Flex>
    </div>
  );

  if (loading) {
    return (
      <div className="widget-container">
        <div className="widget-main p-4">
          <div className="space-y-4">
            <Skeleton className="h-8 w-1/3" />
            <Skeleton className="h-40 w-full rounded-lg" />
            <SkeletonText className="h-4 w-full" />
            <SkeletonText className="h-4 w-2/3" />
            <Separator />
            {[...Array(5)].map((_, i) => (
              <SkeletonText key={i} className="h-5 w-full" />
            ))}
          </div>
        </div>
      </div>
    );
  }

  if (!recipe) {
    return (
      <div className="widget-container">
        <div className="widget-main p-4 text-center py-12">
          <Icon name="bookOpen" size={48} className="mx-auto mb-4 text-muted" />
          <Text size="lg" color="secondary" weight="medium">
            {error ? 'Kunde inte ladda receptet' : 'Välj ett recept för att se detaljer'}
          </Text>
          {error && <Text size="sm" color="secondary" className="mt-2">{error}</Text>}
        </div>
      </div>
    );
  }

  return (
    <div className={`widget-container ${getRecipeTheme(recipe?.categories)}`}>
      <div className="widget-main p-4">
        <div className="space-y-6 max-w-3xl mx-auto">
          {/* Header with image */}
          {(recipe.image ?? recipe.image_url ?? recipe.imageUrl) && (
            <div className="relative h-48 w-full rounded-lg overflow-hidden">
              <img src={recipe.image ?? recipe.image_url ?? recipe.imageUrl} alt={recipe.name} className="w-full h-full object-cover" />
            </div>
          )}

          {/* Title and description */}
          <div>
            <Text weight="bold" size="2xl" className="mb-2">{recipe.name}</Text>
            {recipe.description && <Text color="secondary" className="mb-4">{recipe.description}</Text>}
            {recipe.url && (
              <Button color="secondary" variant="ghost" size="sm" onClick={() => window.open(recipe.url, '_blank', 'noopener')}>
                <Icon name="externalLink" size={14} className="mr-1" />
                Visa på Coop.se
              </Button>
            )}
            {recipe.difficulty && (
              <Badge color="secondary" variant="soft" size="md" className="ml-2">
                {recipe.difficulty}
              </Badge>
            )}
          </div>

          {/* Meta badges */}
          <Flex gap="2" wrap="wrap" className="mb-4">
            {recipe.servings && (
              <Badge color={isScaled ? 'info' : 'secondary'} variant={isScaled ? 'solid' : 'soft'} size="md">
                {isScaled ? (
                  <>
                    <Icon name="arrowRight" size={12} className="mr-1" />
                    {originalServings} → {currentServings} portioner
                  </>
                ) : (
                  <>
                    <Icon name="users" size={12} className="mr-1" />
                    {recipe.servings} portioner
                  </>
                )}
              </Badge>
            )}
            {recipe.total_time && (
              <Badge color="secondary" variant="soft" size="md">
                <Icon name="clock" size={12} className="mr-1" />
                {formatTime(recipe.total_time)}
              </Badge>
            )}
            {(recipe.cook_time ?? recipe.cooking_time_minutes) !== undefined && (recipe.cook_time ?? recipe.cooking_time_minutes) !== null && (
              <Badge color="secondary" variant="soft" size="md">
                <Icon name="clock" size={12} className="mr-1" />
                Tillagning: {typeof (recipe.cook_time ?? recipe.cooking_time_minutes) === 'string' ? (recipe.cook_time ?? recipe.cooking_time_minutes) : formatTime((recipe.cook_time ?? recipe.cooking_time_minutes) as number)}
              </Badge>
            )}
            {recipe.prep_time !== undefined && recipe.prep_time !== null && recipe.prep_time !== '' && (
              <Badge color="secondary" variant="soft" size="md">
                <Icon name="clock" size={12} className="mr-1" />
                Förberedelse: {typeof recipe.prep_time === 'string' ? recipe.prep_time : formatTime(recipe.prep_time)}
              </Badge>
            )}
            {recipe.oven_temp && (
              <Badge color="secondary" variant="soft" size="md">
                <Icon name="clock" size={12} className="mr-1" />
                Ugn: {recipe.oven_temp}°C
              </Badge>
            )}
            {typeof recipe.rating === 'number' && recipe.rating > 0 && (
              <Badge color="secondary" variant="soft" size="md">
                <Icon name="star" size={12} className="mr-1" />
                {recipe.rating.toFixed(1)}
              </Badge>
            )}
            {recipe.categories && recipe.categories.map((cat, idx) => (
              <Badge key={idx} color="secondary" variant="soft" size="sm">
                {cat}
              </Badge>
            ))}
          </Flex>

          {/* Portion Scaling */}
          <Card className="mb-6">
            <CardContent className="p-4">
              <Flex align="center" justify="space-between" wrap="wrap" gap="3">
                <Flex align="center" gap="3">
                  <Text weight="medium" color="secondary">
                    Justera portioner:
                  </Text>
                  <Flex align="center" gap="2">
                    <Button color="secondary" variant="outline" size="sm" onClick={() => handleScale(Math.max(1, Number(currentServings) - 1))} disabled={scalingInProgress || Number(currentServings) <= 1}>
                      <Icon name="chevronLeft" size={16} />
                    </Button>
                    <Input
                      type="number"
                      min="1"
                      max="50"
                      value={currentServings}
                      onChange={(e) => {
                        const val = parseInt(e.target.value);
                        if (!isNaN(val) && val >= 1 && val <= 50) {
                          handleScale(val);
                        }
                      }}
                      className="w-20 text-center"
                      size="sm"
                    />
                    <Button color="secondary" variant="outline" size="sm" onClick={() => handleScale(Math.min(50, Number(currentServings) + 1))} disabled={scalingInProgress || Number(currentServings) >= 50}>
                      <Icon name="chevronRight" size={16} />
                    </Button>
                  </Flex>
                </Flex>
                {isScaled && (
                  <Button color="secondary" variant="ghost" size="sm" onClick={() => handleScale(Number(originalServings))}>
                    Återställ till original ({originalServings})
                  </Button>
                )}
              </Flex>
              {scalingInProgress && (
                <Flex align="center" gap="2" className="mt-2 text-sm color-secondary">
                  <Icon name="spin" size={14} className="animate-spin" />
                  Skalar recept...
                </Flex>
              )}
            </CardContent>
          </Card>

          {/* Error Display */}
          {(error || lastError) && (
            <Alert color="danger" className="mb-4" title={error ?? lastError ?? ''} />
          )}

          {/* Nutrition Info (backend emits {} when absent — don't render empty card) */}
          {recipe.nutrition && Object.keys(recipe.nutrition).length > 0 && (
            <Card className="mb-6">
              <CardHeader>
                <CardTitle>Näringsvärde (per portion)</CardTitle>
              </CardHeader>
              <CardContent>
                <Flex gap="4" wrap="wrap">
                  {recipe.nutrition.protein_gram !== undefined && (
                    <Card className="nutrition-card flex-1 min-w-[120px]">
                      <CardContent className="p-4 text-center">
                        <Text weight="bold" size="xl" color="primary">{recipe.nutrition.protein_gram}g</Text>
                        <Text size="xs" color="secondary">Protein</Text>
                      </CardContent>
                    </Card>
                  )}
                  {recipe.nutrition.carb_gram !== undefined && (
                    <Card className="nutrition-card flex-1 min-w-[120px]">
                      <CardContent className="p-4 text-center">
                        <Text weight="bold" size="xl" color="primary">{recipe.nutrition.carb_gram}g</Text>
                        <Text size="xs" color="secondary">Kolhydrater</Text>
                      </CardContent>
                    </Card>
                  )}
                  {recipe.nutrition.fat_gram !== undefined && (
                    <Card className="nutrition-card flex-1 min-w-[120px]">
                      <CardContent className="p-4 text-center">
                        <Text weight="bold" size="xl" color="secondary">{recipe.nutrition.fat_gram}g</Text>
                        <Text size="xs" color="secondary">Fett</Text>
                      </CardContent>
                    </Card>
                  )}
                </Flex>
              </CardContent>
            </Card>
          )}

          {/* Ingredients */}
          <Card className="mb-6">
            <CardHeader>
              <CardTitle>Ingredienser</CardTitle>
            </CardHeader>
            <CardContent>
              {recipe.scaled_ingredient_groups && recipe.scaled_ingredient_groups.length > 0 ? (
                recipe.scaled_ingredient_groups.map((group, idx) => renderIngredientGroup(group, idx))
              ) : recipe.ingredient_groups && recipe.ingredient_groups.length > 0 ? (
                recipe.ingredient_groups.map((group, idx) => renderIngredientGroup(group, idx))
              ) : recipe.ingredients && recipe.ingredients.length > 0 ? (
                <Flex direction="column" gap="1">
                  {recipe.ingredients.map((ing, i) => renderIngredient({ ...ing, key: i }))}
                </Flex>
              ) : (
                <Text color="secondary" className="text-center py-8">
                  Inga ingredienser tillgängliga
                </Text>
              )}
            </CardContent>
          </Card>

          {/* Instructions */}
          {recipe.instructions && recipe.instructions.length > 0 && (
            <Card className="mb-6">
              <CardHeader>
                <CardTitle>Instruktioner</CardTitle>
              </CardHeader>
              <CardContent>
                <Flex direction="column" gap="4">
                  {recipe.instructions.map((step, idx) => (
                    <Flex gap="3" key={idx} className="pb-3 last:pb-0">
                      <div className="flex-shrink-0 w-8 h-8 rounded-full bg-primary text-white flex items-center justify-center text-sm font-bold">
                        {idx + 1}
                      </div>
                      <Text size="sm" className="pt-1 flex-1">{step}</Text>
                    </Flex>
                  ))}
                </Flex>
              </CardContent>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}