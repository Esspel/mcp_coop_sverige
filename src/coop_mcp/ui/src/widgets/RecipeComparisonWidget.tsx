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
  ingredients_count?: number;
  nutrition?: {
    protein_gram?: number;
    carb_gram?: number;
    fat_gram?: number;
  };
}

interface ComparisonResult {
  recipes: Recipe[];
  total: number;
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
      // Extract recipe IDs from initial result
      setSelectedRecipeIds(initialResult.recipes.map((r) => r.id));
    }
  }, []); // Only run once on mount

  const handleCompare = useCallback(() => {
    if (selectedRecipeIds.length >= 2) {
      compareRecipes(selectedRecipeIds);
    }
  }, [selectedRecipeIds, compareRecipes]);

  const formatTime = (minutes?: number) => {
    if (!minutes) return '—';
    const h = Math.floor(minutes / 60);
    const m = minutes % 60;
    return h > 0 ? `${h}h ${m}min` : `${m}min`;
  };

  const getDifficultyLabel = (time?: number) => {
    if (!time) return '—';
    if (time <= 20) return 'Snabb';
    if (time <= 45) return 'Enkel';
    if (time <= 90) return 'Medel';
    return 'Avancerad';
  };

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
                  .filter((r) => selectedRecipeIds.includes(r.id))
                  .map((recipe) => (
                    <Badge
                      key={recipe.id}
                      color="secondary"
                      variant="soft"
                      size="md"
                      className="gap-1"
                    >
                      {recipe.image && (
                        <img src={recipe.image} alt="" className="w-5 h-5 rounded" />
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
                <Card key={recipe.id} className={`comparison-card ${getRecipeTheme(recipe.categories)}`}>
                  {recipe.image && (
                    <div className="relative h-32 w-full overflow-hidden rounded-t-lg">
                      <img
                        src={recipe.image}
                        alt={recipe.name}
                        className="w-full h-full object-cover"
                      />
                    </div>
                  )}
                  <CardContent className="p-3">
                    <CardTitle className="text-sm line-clamp-2 mb-2">{recipe.name}</CardTitle>
                    <Flex gap="1" wrap="wrap" className="mb-2">
                      {recipe.servings && (
                        <Badge color="secondary" variant="soft" size="sm">
                          <Icon name="users" size={10} className="mr-1" />
                          {recipe.servings}p
                        </Badge>
                      )}
                      {recipe.total_time && (
                        <Badge color="secondary" variant="soft" size="sm">
                          <Icon name="clock" size={10} className="mr-1" />
                          {formatTime(recipe.total_time)}
                        </Badge>
                      )}
                      {recipe.rating && (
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
                          <TableHead key={recipe.id} className="text-center">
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
                          <TableCell key={recipe.id} className="text-center">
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
                          <TableCell key={recipe.id} className="text-center">
                            {formatTime(recipe.total_time)}
                          </TableCell>
                        ))}
                      </TableRow>

                      {/* Prep time */}
                      {comparisonData.recipes.some((r) => r.prep_time) && (
                        <TableRow>
                          <TableCell>
                            <Text weight="medium" size="sm">Förberedelse</Text>
                          </TableCell>
                          {comparisonData.recipes.map((recipe) => (
                            <TableCell key={recipe.id} className="text-center">
                              {formatTime(recipe.prep_time)}
                            </TableCell>
                          ))}
                        </TableRow>
                      )}

                      {/* Cook time */}
                      {comparisonData.recipes.some((r) => r.cook_time) && (
                        <TableRow>
                          <TableCell>
                            <Text weight="medium" size="sm">Tillagning</Text>
                          </TableCell>
                          {comparisonData.recipes.map((recipe) => (
                            <TableCell key={recipe.id} className="text-center">
                              {formatTime(recipe.cook_time)}
                            </TableCell>
                          ))}
                        </TableRow>
                      )}

                      {/* Difficulty */}
                      <TableRow>
                        <TableCell>
                          <Text weight="medium" size="sm">Svårighet</Text>
                        </TableCell>
                        {comparisonData.recipes.map((recipe) => (
                          <TableCell key={recipe.id} className="text-center">
                            {getDifficultyLabel(recipe.total_time)}
                          </TableCell>
                        ))}
                      </TableRow>

                      {/* Rating */}
                      {comparisonData.recipes.some((r) => r.rating) && (
                        <TableRow>
                          <TableCell>
                            <Text weight="medium" size="sm">Betyg</Text>
                          </TableCell>
                          {comparisonData.recipes.map((recipe) => (
                            <TableCell key={recipe.id} className="text-center">
                              {recipe.rating ? (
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
                            <TableCell key={recipe.id} className="text-center">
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
                              <TableCell key={recipe.id} className="text-center">
                                {recipe.nutrition?.protein_gram ?? '—'}
                              </TableCell>
                            ))}
                          </TableRow>
                          <TableRow>
                            <TableCell>
                              <Text weight="medium" size="sm">Kolhydrater (g/portion)</Text>
                            </TableCell>
                            {comparisonData.recipes.map((recipe) => (
                              <TableCell key={recipe.id} className="text-center">
                                {recipe.nutrition?.carb_gram ?? '—'}
                              </TableCell>
                            ))}
                          </TableRow>
                          <TableRow>
                            <TableCell>
                              <Text weight="medium" size="sm">Fett (g/portion)</Text>
                            </TableCell>
                            {comparisonData.recipes.map((recipe) => (
                              <TableCell key={recipe.id} className="text-center">
                                {recipe.nutrition?.fat_gram ?? '—'}
                              </TableCell>
                            ))}
                          </TableRow>
                        </>
                      )}

                      {/* Ingredients count */}
                      {comparisonData.recipes.some((r) => r.ingredients_count) && (
                        <TableRow>
                          <TableCell>
                            <Text weight="medium" size="sm">Antal ingredienser</Text>
                          </TableCell>
                          {comparisonData.recipes.map((recipe) => (
                            <TableCell key={recipe.id} className="text-center">
                              {recipe.ingredients_count ?? '—'}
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
                                <TableCell key={recipe.id} className="text-center">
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