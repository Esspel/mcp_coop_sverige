import { useState, useEffect, useCallback } from 'react';
import {
  Button,
  Icon,
  Card,
  CardHeader,
  CardTitle,
  CardDescription,
  CardContent,
  Flex,
  Text,
  Table,
  TableHeader,
  TableBody,
  TableRow,
  TableCell,
  TableHead,
  Badge,
  Input,
  Alert,
  Skeleton,
  SkeletonText,
  Separator,
} from '../lib/apps-sdk-ui';
import { useMcpTool, McpToolResult } from '../hooks/useMcpTool';

/**
 * Coop's 6 SEO/GEO themes - maps recipe categories to theme classes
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
  id?: number | string;
  recipe_id?: number | string;
  name: string;
  description?: string;
  url?: string;
  image?: string;
  image_url?: string;
  rating?: number;
  difficulty?: string;
  servings?: number | string;
  categories?: string[];
  cook_time?: number | string;
  cooking_time_minutes?: number;
  prep_time?: number | string;
  prep_time_minutes?: number;
  total_time?: number | string;
  ingredients_count?: number;
  ingredients?: any[];
  calories_per_serving?: number;
  nutrition?: {
    protein_gram?: number;
    carb_gram?: number;
    fat_gram?: number;
    calories_per_serving?: number;
  };
}

function recipeId(r: Recipe): string {
  return String(r.id ?? r.recipe_id ?? r.name);
}

interface ComparisonResult {
  recipes: Recipe[];
  total?: number;
  count?: number;
  comparison?: {
    common: Record<string, any>;
    differences: Record<string, Record<string, any>>;
  };
}

interface ComparisonArgs {
  recipe_ids?: (number | string)[];
  urls?: string[];
}

interface ComparisonWidgetProps {
  initialArgs?: ComparisonArgs;
  initialResult?: ComparisonResult;
}

export function RecipeComparisonWidget({ initialArgs, initialResult }: ComparisonWidgetProps) {
  const { callTool, loading: toolLoading, lastError, isConnected } = useMcpTool();
  const [comparisonData, setComparisonData] = useState<ComparisonResult | null>(initialResult ?? null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedRecipeIds, setSelectedRecipeIds] = useState<(number | string)[]>(
    initialArgs?.recipe_ids ?? []
  );
  const [searchQuery, setSearchQuery] = useState('');

  // Compare recipes
  const compareRecipes = useCallback(
    async (ids: (number | string)[]) => {
      if (!isConnected) {
        setError('Not connected to MCP host');
        return;
      }

      if (ids.length < 2) {
        setError('Välj minst 2 recept för jämförelse');
        return;
      }

      if (ids.length > 5) {
        setError('Maximalt 5 recept kan jämföras samtidigt');
        return;
      }

      setLoading(true);
      setError(null);

      try {
        const result: McpToolResult<ComparisonResult> = await callTool<ComparisonResult>(
          'compare_recipes',
          { recipe_ids: ids }
        );

        if (result.isError) {
          setError(result.error || 'Jämförelse misslyckades');
          setComparisonData(null);
        } else if (result.data) {
          setComparisonData(result.data);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Jämförelse misslyckades');
        setComparisonData(null);
      } finally {
        setLoading(false);
      }
    },
    [callTool, isConnected]
  );

  // Handle initial load
  useEffect(() => {
    if (initialArgs?.recipe_ids && initialArgs.recipe_ids.length >= 2) {
      setSelectedRecipeIds(initialArgs.recipe_ids);
      compareRecipes(initialArgs.recipe_ids);
    } else if (initialResult) {
      setComparisonData(initialResult);
      setSelectedRecipeIds(initialResult.recipes.map((r) => r.id ?? r.recipe_id ?? r.name));
    }
  }, []); // Only run once on mount

  const handleCompare = useCallback(() => {
    if (selectedRecipeIds.length >= 2) {
      compareRecipes(selectedRecipeIds);
    }
  }, [selectedRecipeIds, compareRecipes]);

  const formatTime = (value?: number | string) => {
    if (value === undefined || value === null || value === '') return '—';
    if (typeof value === 'string') return value;
    if (!value) return '—';
    const h = Math.floor(value / 60);
    const m = value % 60;
    return h > 0 ? `${h}h ${m}min` : `${m}min`;
  };

  const recipeTime = (r: Recipe) => r.total_time ?? r.cooking_time_minutes ?? r.cook_time;
  const recipePrep = (r: Recipe) => r.prep_time ?? r.prep_time_minutes;
  const recipeCook = (r: Recipe) => r.cook_time ?? r.cooking_time_minutes;
  const recipeImage = (r: Recipe) => r.image ?? r.image_url;
  const recipeCalories = (r: Recipe) => r.nutrition?.calories_per_serving ?? r.calories_per_serving;

  const handleAddFromSearch = useCallback(async () => {
    const query = searchQuery.trim();
    if (!query) return;
    setLoading(true);
    setError(null);
    try {
      const found = await callTool<{ recipes?: Recipe[]; items?: Recipe[] }>('search_recipes', { query, limit: 5 });
      if (found.isError || !found.data) {
        setError(found.error || 'Sökningen misslyckades');
        return;
      }
      const candidates = found.data.recipes ?? found.data.items ?? [];
      const next = candidates.find((c) => !selectedRecipeIds.includes(c.id ?? c.recipe_id ?? c.name));
      if (!next) {
        setError('Inga nya recept hittades för den sökningen');
        return;
      }
      const nextIds = [...selectedRecipeIds, next.id ?? next.recipe_id ?? next.name];
      setSelectedRecipeIds(nextIds);
      await compareRecipes(nextIds);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sökningen misslyckades');
    } finally {
      setLoading(false);
    }
  }, [searchQuery, selectedRecipeIds, callTool, compareRecipes]);

  if (loading || toolLoading) {
    return (
      <div className="widget-container">
        <div className="widget-main p-4">
          <div className="space-y-4">
            <Skeleton className="h-8 w-1/3" />
            <Skeleton className="h-40 w-full rounded-lg" />
            <SkeletonText className="h-4 w-full" />
            <Separator />
            {[...Array(5)].map((_, i) => (
              <SkeletonText key={i} className="h-5 w-full" />
            ))}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="widget-container">
      <div className="widget-main p-4">
        {/* Header */}
        <div className="mb-6">
          <Text weight="bold" size="xl" color="primary">
            Jämför recept
          </Text>
          <Text size="sm" color="secondary" className="mt-1">
            Välj 2-5 recept för att se en detaljerad jämförelse
          </Text>
        </div>

        {/* Recipe Selector */}
        <Card className="mb-6">
          <CardHeader>
            <CardTitle>Välj recept att jämföra</CardTitle>
            <CardDescription>
              Valda: {selectedRecipeIds.length} / 5
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Flex gap="2" wrap="wrap" className="mb-4">
              <Input
                placeholder="Sök recept att lägga till..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                startAdornment={<Icon name="search" size={20} />}
                className="flex-1 min-w-[250px]"
              />
              <Button
                color="secondary"
                variant="outline"
                onClick={handleAddFromSearch}
                disabled={!searchQuery.trim() || loading || selectedRecipeIds.length >= 5}
                size="lg"
              >
                Lägg till översta träffen
              </Button>
              <Button
                color="primary"
                variant="solid"
                onClick={handleCompare}
                disabled={selectedRecipeIds.length < 2 || loading}
                size="lg"
              >
                Jämför {selectedRecipeIds.length} recept
              </Button>
            </Flex>

            {selectedRecipeIds.length > 0 && comparisonData && (
              <Flex gap="2" wrap="wrap">
                {comparisonData.recipes
                  .filter((r) => selectedRecipeIds.some((id) => String(id) === recipeId(r)))
                  .map((recipe) => (
                    <Badge
                      key={recipeId(recipe)}
                      color="secondary"
                      variant="soft"
                      size="md"
                      className="gap-1"
                    >
                      {recipeImage(recipe) && (
                        <img src={recipeImage(recipe)} alt="" className="w-5 h-5 rounded" />
                      )}
                      {recipe.name}
                    </Badge>
                  ))}
              </Flex>
            )}

            {selectedRecipeIds.length < 2 && (
              <Alert color="info" title="Lägg till recept" description="Lägg till minst 2 recept för att kunna jämföra" className="mt-4" />
            )}

            {(error || lastError) && (
              <Alert color="danger" title="Fel" description={error ?? lastError ?? ''} className="mt-4" />
            )}
          </CardContent>
        </Card>

        {/* Comparison Results */}
        {comparisonData && comparisonData.recipes.length > 0 && (
          <div className="space-y-6">
            {/* Recipe Overview Cards */}
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
              {comparisonData.recipes.map((recipe) => (
                <Card key={recipeId(recipe)} className={`comparison-card ${getRecipeTheme(recipe.categories)}`}>
                  {recipeImage(recipe) && (
                    <div className="relative h-32 w-full overflow-hidden rounded-t-lg">
                      <img
                        src={recipeImage(recipe)}
                        alt={recipe.name}
                        className="w-full h-full object-cover"
                      />
                    </div>
                  )}
                  <CardContent className="p-3">
                    <CardTitle className="text-sm line-clamp-2 mb-2">{recipe.name}</CardTitle>
                    <Flex gap="1" wrap="wrap" className="mb-2">
                      {recipe.servings !== undefined && recipe.servings !== '' && recipe.servings !== null && (
                        <Badge color="secondary" variant="soft" size="sm">
                          <Icon name="users" size={10} className="mr-1" />
                          {recipe.servings}p
                        </Badge>
                      )}
                      {recipeTime(recipe) !== undefined && recipeTime(recipe) !== null && recipeTime(recipe) !== '' && (
                        <Badge color="secondary" variant="soft" size="sm">
                          <Icon name="clock" size={10} className="mr-1" />
                          {formatTime(recipeTime(recipe))}
                        </Badge>
                      )}
                      {recipe.rating !== undefined && recipe.rating !== null && recipe.rating > 0 && (
                        <Badge color="warning" variant="soft" size="sm">
                          <Icon name="star" size={10} className="mr-1" />
                          {recipe.rating.toFixed(1)}
                        </Badge>
                      )}
                    </Flex>
                    {recipe.categories && recipe.categories.slice(0, 2).map((cat, idx) => (
                      <Badge key={idx} color="secondary" variant="soft" size="sm">
                        {cat}
                      </Badge>
                    ))}
                  </CardContent>
                </Card>
              ))}
            </div>

            {/* Detailed Comparison Table */}
            <Card>
              <CardHeader>
                <CardTitle>Detaljerad jämförelse</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="overflow-x-auto">
                  <Table className="comparison-table">
                    <TableHeader>
                      <TableRow>
                        <TableHead>Egenskap</TableHead>
                        {comparisonData.recipes.map((recipe) => (
                          <TableHead key={recipeId(recipe)} className="text-center">
                            <Text weight="medium" size="sm">{recipe.name}</Text>
                          </TableHead>
                        ))}
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {/* Servings */}
                      <TableRow>
                        <TableCell>
                          <Text weight="medium" size="sm">Portioner</Text>
                        </TableCell>
                        {comparisonData.recipes.map((recipe) => (
                          <TableCell key={recipeId(recipe)} className="text-center">
                            {recipe.servings ?? '—'}
                          </TableCell>
                        ))}
                      </TableRow>

                      {/* Total time */}
                      <TableRow>
                        <TableCell>
                          <Text weight="medium" size="sm">Total tid</Text>
                        </TableCell>
                        {comparisonData.recipes.map((recipe) => (
                          <TableCell key={recipeId(recipe)} className="text-center">
                            {formatTime(recipeTime(recipe))}
                          </TableCell>
                        ))}
                      </TableRow>

                      {/* Prep time */}
                      {comparisonData.recipes.some((r) => recipePrep(r) !== undefined && recipePrep(r) !== null && recipePrep(r) !== '') && (
                        <TableRow>
                          <TableCell>
                            <Text weight="medium" size="sm">Förberedelse</Text>
                          </TableCell>
                          {comparisonData.recipes.map((recipe) => (
                            <TableCell key={recipeId(recipe)} className="text-center">
                              {formatTime(recipePrep(recipe))}
                            </TableCell>
                          ))}
                        </TableRow>
                      )}

                      {/* Cook time */}
                      {comparisonData.recipes.some((r) => recipeCook(r) !== undefined && recipeCook(r) !== null && recipeCook(r) !== '') && (
                        <TableRow>
                          <TableCell>
                            <Text weight="medium" size="sm">Tillagning</Text>
                          </TableCell>
                          {comparisonData.recipes.map((recipe) => (
                            <TableCell key={recipeId(recipe)} className="text-center">
                              {formatTime(recipeCook(recipe))}
                            </TableCell>
                          ))}
                        </TableRow>
                      )}

                      {/* Difficulty — only what Coop reports; never derived from time */}
                      <TableRow>
                        <TableCell>
                          <Text weight="medium" size="sm">Svårighet</Text>
                        </TableCell>
                        {comparisonData.recipes.map((recipe) => (
                          <TableCell key={recipeId(recipe)} className="text-center">
                            {recipe.difficulty ?? '—'}
                          </TableCell>
                        ))}
                      </TableRow>

                      {/* Rating */}
                      {comparisonData.recipes.some((r) => r.rating !== undefined && r.rating !== null && r.rating > 0) && (
                        <TableRow>
                          <TableCell>
                            <Text weight="medium" size="sm">Betyg</Text>
                          </TableCell>
                          {comparisonData.recipes.map((recipe) => (
                            <TableCell key={recipeId(recipe)} className="text-center">
                              {recipe.rating !== undefined && recipe.rating !== null && recipe.rating > 0 ? (
                                <Flex align="center" justify="center" gap="1">
                                  <Icon name="star" size={12} className="text-warning" />
                                  {recipe.rating.toFixed(1)}
                                </Flex>
                              ) : (
                                '—'
                              )}
                            </TableCell>
                          ))}
                        </TableRow>
                      )}

                      {/* Categories */}
                      {comparisonData.recipes.some((r) => r.categories && r.categories.length > 0) && (
                        <TableRow>
                          <TableCell>
                            <Text weight="medium" size="sm">Kategorier</Text>
                          </TableCell>
                          {comparisonData.recipes.map((recipe) => (
                            <TableCell key={recipeId(recipe)} className="text-center">
                              {recipe.categories && recipe.categories.length > 0 ? (
                                <Flex gap="1" justify="center" wrap="wrap">
                                  {recipe.categories.map((cat, idx) => (
                                    <Badge key={idx} color="secondary" variant="soft" size="sm">
                                      {cat}
                                    </Badge>
                                  ))}
                                </Flex>
                              ) : (
                                '—'
                              )}
                            </TableCell>
                          ))}
                        </TableRow>
                      )}

                      {/* Nutrition */}
                      {comparisonData.recipes.some((r) => r.nutrition) && (
                        <>
                          <TableRow>
                            <TableCell>
                              <Text weight="medium" size="sm">Protein (g/portion)</Text>
                            </TableCell>
                            {comparisonData.recipes.map((recipe) => (
                              <TableCell key={recipeId(recipe)} className="text-center">
                                {recipe.nutrition?.protein_gram ?? '—'}
                              </TableCell>
                            ))}
                          </TableRow>
                          <TableRow>
                            <TableCell>
                              <Text weight="medium" size="sm">Kolhydrater (g/portion)</Text>
                            </TableCell>
                            {comparisonData.recipes.map((recipe) => (
                              <TableCell key={recipeId(recipe)} className="text-center">
                                {recipe.nutrition?.carb_gram ?? '—'}
                              </TableCell>
                            ))}
                          </TableRow>
                          <TableRow>
                            <TableCell>
                              <Text weight="medium" size="sm">Fett (g/portion)</Text>
                            </TableCell>
                            {comparisonData.recipes.map((recipe) => (
                              <TableCell key={recipeId(recipe)} className="text-center">
                                {recipe.nutrition?.fat_gram ?? '—'}
                              </TableCell>
                            ))}
                          </TableRow>
                        </>
                      )}

                      {/* Ingredients count */}
                      {comparisonData.recipes.some((r) => r.ingredients_count !== undefined || (r.ingredients && r.ingredients.length > 0)) && (
                        <TableRow>
                          <TableCell>
                            <Text weight="medium" size="sm">Antal ingredienser</Text>
                          </TableCell>
                          {comparisonData.recipes.map((recipe) => (
                            <TableCell key={recipeId(recipe)} className="text-center">
                              {recipe.ingredients_count ?? recipe.ingredients?.length ?? '—'}
                            </TableCell>
                          ))}
                        </TableRow>
                      )}

                      {comparisonData.recipes.some((r) => recipeCalories(r) !== undefined && recipeCalories(r) !== null) && (
                        <TableRow>
                          <TableCell>
                            <Text weight="medium" size="sm">Energi (kcal/portion)</Text>
                          </TableCell>
                          {comparisonData.recipes.map((recipe) => (
                            <TableCell key={recipeId(recipe)} className="text-center">
                              {recipeCalories(recipe) ?? '—'}
                            </TableCell>
                          ))}
                        </TableRow>
                      )}

                      {/* Differences from server comparison result */}
                      {comparisonData.comparison?.differences && (
                        <>
                          {Object.entries(comparisonData.comparison.differences).map(([key, values]) => (
                            <TableRow key={key}>
                              <TableCell>
                                <Text weight="medium" size="sm">{key}</Text>
                              </TableCell>
                              {comparisonData.recipes.map((recipe) => (
                                <TableCell key={recipeId(recipe)} className="text-center">
                                  {values[recipe.name] !== undefined
                                    ? String(values[recipe.name])
                                    : '—'}
                                </TableCell>
                              ))}
                            </TableRow>
                          ))}
                        </>
                      )}
                    </TableBody>
                  </Table>
                </div>
              </CardContent>
            </Card>

            {/* Common attributes */}
            {comparisonData.comparison?.common && Object.keys(comparisonData.comparison.common).length > 0 && (
              <Card>
                <CardHeader>
                  <CardTitle>Gemensamma egenskaper</CardTitle>
                </CardHeader>
                <CardContent>
                  <Flex gap="3" wrap="wrap">
                    {Object.entries(comparisonData.comparison.common).map(([key, value]) => (
                      <Badge key={key} color="success" variant="soft" size="sm">
                        {key}: {String(value)}
                      </Badge>
                    ))}
                  </Flex>
                </CardContent>
              </Card>
            )}
          </div>
        )}

        {/* Empty state */}
        {!comparisonData && selectedRecipeIds.length < 2 && (
          <div className="text-center py-12">
            <Icon name="bookOpen" size={48} className="mx-auto mb-4 text-muted" />
            <Text size="lg" color="secondary" weight="medium">
              Välj recept för att jämföra
            </Text>
            <Text size="sm" color="secondary" className="mt-2">
              Sök efter recept i sökvyn och lägg till dem här
            </Text>
          </div>
        )}
      </div>
    </div>
  );
}