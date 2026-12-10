import { useState, useEffect, useCallback } from 'react';
import {
  Button,
  Badge,
  Input,
  Icon,
  Alert,
  Card,
  CardTitle,
  CardDescription,
  CardContent,
  Flex,
  Text,
  Skeleton,
  SkeletonText,
  Select,
} from '../lib/apps-sdk-ui';
import { useMcpTool, McpToolResult } from '../hooks/useMcpTool';
import * as Icons from '@openai/apps-sdk-ui/components/Icon';

interface CondFilter {
  field?: string;
  value: string;
}

interface SearchParams {
  query?: string;
  ingredients?: string[];
  category?: string;
  meal_type?: string;
  difficulty?: string;
  max_time_minutes?: number;
  min_rating?: number;
  special_diet?: string[];
  limit?: number;
  sort_by?: string;
  must?: CondFilter[] | string;
  should?: CondFilter[] | string;
  must_not?: CondFilter[] | string;
  exclude_ids?: (number | string)[];
}

interface Recipe {
  id: number | string;
  recipe_id?: number | string;
  name: string;
  description?: string;
  url?: string;
  image?: string;
  image_url?: string;
  rating?: number;
  cooking_time?: number | string;
  cooking_time_minutes?: number;
  difficulty?: string;
  servings?: number | string;
  categories?: string[];
}

/**
 * Coop's 6 SEO/GEO themes - maps recipe categories to theme classes
 * These themes are applied to recipe cards for visual differentiation
 */
export function getRecipeTheme(categories: string[] | undefined): string {
  if (!categories || categories.length === 0) return 'recipe-theme-middag';

  // Priority order: check for specific themes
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

interface SearchResultData {
  items?: Recipe[];
  recipes?: Recipe[];
  // Canonical count split: upstream_total=Coop catalogue count,
  // filtered_count=matches in the fetched page before limit.
  // Legacy `total` aliases upstream_total — never a match count.
  upstream_total?: number;
  returned_count?: number;
  filtered_count?: number;
  count_is_partial?: boolean;
  total?: number;
  returned?: number;
  categories?: string[];
  facets?: unknown;
  filter_metadata?: Record<string, unknown>;
}

function resultRecipes(data: SearchResultData): Recipe[] {
  const list = data.recipes ?? data.items ?? [];
  const seen = new Set<string>();
  return list.filter((r) => {
    const key = String(r.id ?? r.recipe_id ?? r.name);
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

function parseCondInput(text: string): CondFilter[] | undefined {
  const trimmed = text.trim();
  if (!trimmed) return undefined;
  try {
    const parsed = JSON.parse(trimmed);
    if (Array.isArray(parsed)) return parsed as CondFilter[];
    if (parsed && typeof parsed === 'object') return [parsed as CondFilter];
  } catch {
    // Fall through to plain-value parsing.
  }
  return trimmed
    .split(',')
    .map((v) => v.trim())
    .filter(Boolean)
    .map((value) => (/^ingredients?:/i.test(value) ? { field: 'ingredients', value: value.replace(/^ingredients?:\s*/i, '').trim() } : { value }));
}

interface SearchResultsWidgetProps {
  initialArgs?: SearchParams;
  initialResult?: SearchResultData;
}

export function SearchResultsWidget({ initialArgs, initialResult }: SearchResultsWidgetProps) {
  const { callTool, loading: toolLoading, lastError, isConnected } = useMcpTool();
  const [recipes, setRecipes] = useState<Recipe[]>(initialResult ? resultRecipes(initialResult) : []);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(initialArgs ? null : 'Enter a search query');
  const [filteredCount, setFilteredCount] = useState(initialResult?.filtered_count ?? initialResult?.total ?? 0);
  const [countIsPartial, setCountIsPartial] = useState(initialResult?.count_is_partial ?? false);
  const [categories, setCategories] = useState<string[]>(initialResult?.categories ?? []);
  const [searchParams, setSearchParams] = useState<SearchParams>(initialArgs ?? { query: '' });
  const [filterExpanded, setFilterExpanded] = useState(false);
  const [pendingSearch, setPendingSearch] = useState<SearchParams | null>(null);

  // Perform the actual search
  const performSearch = useCallback(
    async (params: SearchParams) => {
      if (!isConnected) {
        setError('Not connected to MCP host');
        return;
      }

      setLoading(true);
      setError(null);

      try {
        // Clean up params - remove undefined values; must/should/must_not go out as {field,value} objects, never raw strings
        const cleanParams: Record<string, unknown> = {};
        Object.entries(params).forEach(([key, value]) => {
          if (value !== undefined && value !== '' && value !== null) {
            if (Array.isArray(value) && value.length === 0) return;
            if ((key === 'must' || key === 'should' || key === 'must_not') && typeof value === 'string') {
              const parsed = parseCondInput(value);
              if (parsed && parsed.length > 0) cleanParams[key] = parsed;
              return;
            }
            cleanParams[key] = value;
          }
        });

        const result: McpToolResult<SearchResultData> = await callTool<SearchResultData>(
          'search_recipes',
          cleanParams
        );

        if (result.isError) {
          setError(result.error || 'Search failed');
          setRecipes([]);
          setFilteredCount(0);
          setCountIsPartial(false);
        } else if (result.data) {
          setRecipes(resultRecipes(result.data));
          setFilteredCount(result.data.filtered_count ?? result.data.total ?? 0);
          setCountIsPartial(result.data.count_is_partial ?? false);
          if (result.data.categories) {
            setCategories(result.data.categories);
          }
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Search failed');
        setRecipes([]);
        setFilteredCount(0);
        setCountIsPartial(false);
      } finally {
        setLoading(false);
      }
    },
    [callTool, isConnected]
  );

  // Handle initial search if args provided
  useEffect(() => {
    if (initialArgs && initialArgs.query) {
      setSearchParams(initialArgs);
      performSearch(initialArgs);
    }
  }, []); // Only run once on mount

  // Handle initial result if provided
  useEffect(() => {
    if (initialResult && !initialArgs) {
      setRecipes(resultRecipes(initialResult));
      setFilteredCount(initialResult.filtered_count ?? initialResult.total ?? 0);
      setCountIsPartial(initialResult.count_is_partial ?? false);
      if (initialResult.categories) {
        setCategories(initialResult.categories);
      }
    }
  }, [initialResult, initialArgs]);

  const handleSearch = useCallback(
    (e: React.FormEvent) => {
      e.preventDefault();
      const params = { ...searchParams };
      setPendingSearch(params);
      performSearch(params);
    },
    [searchParams, performSearch]
  );

  const handleParamChange = useCallback(
    (key: string, value: string | number | string[] | { value: string; label: string } | { value: string; label: string }[] | undefined) => {
      const actualValue = value && typeof value === 'object' && 'value' in value ? value.value : value;
      setSearchParams((prev) => ({ ...prev, [key]: actualValue }));
    },
    []
  );

  const handleClearFilters = useCallback(() => {
    const newParams = { query: '', must: undefined, should: undefined, must_not: undefined };
    setSearchParams(newParams);
    setPendingSearch(newParams);
    performSearch(newParams);
  }, [performSearch]);

  const hasActiveFilters = Object.entries(searchParams).some(
    ([key, value]) => key !== 'query' && value !== undefined && value !== '' && value !== null
  );

  // Render loading skeletons
  const renderSkeletons = () => (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
      {Array.from({ length: 8 }).map((_, i) => (
        <Card key={i} className="h-full">
          <CardContent className="p-4">
            <Skeleton className="h-40 w-full rounded-lg mb-3" />
            <SkeletonText className="h-6 w-3/4 mb-2" />
            <SkeletonText className="h-4 w-1/2 mb-1" />
            <SkeletonText className="h-4 w-1/4" />
          </CardContent>
        </Card>
      ))}
    </div>
  );

  if (loading || toolLoading) {
    return (
      <div className="widget-container">
        <div className="widget-main p-4">
          <div className="mb-6">
            <Text weight="bold" size="xl" color="primary">
              Sök recept
            </Text>
          </div>
          {renderSkeletons()}
        </div>
      </div>
    );
  }

  return (
    <div className="widget-container">
      <div className="widget-main p-4">
        {/* Search Form */}
        <Card className="mb-6">
          <CardContent className="p-4">
            <form onSubmit={handleSearch} className="space-y-4">
              <Flex gap="2" wrap="wrap">
                <Flex className="flex-1" style={{ minWidth: '280px' }} gap="2">
                  <Input
                    type="search"
                    placeholder="Sök recept (t.ex. tacos, lax, vegetariskt)..."
                    value={searchParams.query ?? ''}
                    onChange={(e) => handleParamChange('query', e.target.value)}
                    className="flex-1"
                    size="lg"
                    startAdornment={<Icons.Search width={20} height={20} />}
                  />
                  <Button type="submit" size="lg" color="primary" disabled={!searchParams.query?.trim()}>
                    Sök
                  </Button>
                </Flex>
              </Flex>

              {/* Filters */}
              <div>
                <Flex align="center" gap="3" wrap="wrap" className="mb-3">
                  <Button
                    type="button"
                    variant={filterExpanded ? 'solid' : 'outline'}
                    size="sm"
                    color={filterExpanded ? 'primary' : 'secondary'}
                    onClick={() => setFilterExpanded(!filterExpanded)}
                  >
                    {filterExpanded ? 'Dölj filter' : 'Visa filter'}
                  </Button>
                  {hasActiveFilters && (
                    <Button type="button" variant="ghost" size="sm" color="secondary" onClick={handleClearFilters}>
                      Rensa filter
                    </Button>
                  )}
                </Flex>

                {filterExpanded && (
                  <Flex gap="3" wrap="wrap" className="space-y-3">
                    <Flex className="flex-1" style={{ minWidth: '200px' }} gap="2">
                      <Text size="sm" weight="medium" color="secondary" className="self-center w-24">
                        Kategori
                      </Text>
                      <Select
                        value={searchParams.category ?? ''}
                        onChange={(value) => handleParamChange('category', value || undefined)}
                        placeholder="Alla"
                        options={[
                          { value: '', label: 'Alla' },
                          ...categories.map((cat) => ({ value: cat, label: cat })),
                        ]}
                      />
                    </Flex>

                    <Flex className="flex-1" style={{ minWidth: '200px' }} gap="2">
                      <Text size="sm" weight="medium" color="secondary" className="self-center w-24">
                        Måltidstyp
                      </Text>
                      <Select
                        value={searchParams.meal_type ?? ''}
                        onChange={(value) => handleParamChange('meal_type', value || undefined)}
                        placeholder="Alla"
                        options={[
                          { value: '', label: 'Alla' },
                          { value: 'Middag', label: 'Middag' },
                          { value: 'Frukost', label: 'Frukost' },
                          { value: 'Brunch', label: 'Brunch' },
                          { value: 'Lunch', label: 'Lunch' },
                          { value: 'Efterrätt', label: 'Efterrätt' },
                          { value: 'Mellanmål', label: 'Mellanmål' },
                          { value: 'Fika', label: 'Fika' },
                          { value: 'Förrätt', label: 'Förrätt' },
                          { value: 'Huvudrätt', label: 'Huvudrätt' },
                        ]}
                      />
                    </Flex>

                    <Flex className="flex-1" style={{ minWidth: '200px' }} gap="2">
                      <Text size="sm" weight="medium" color="secondary" className="self-center w-24">
                        Svårighetsgrad
                      </Text>
                      <Select
                        value={searchParams.difficulty ?? ''}
                        onChange={(value) => handleParamChange('difficulty', value || undefined)}
                        placeholder="Alla"
                        options={[
                          { value: '', label: 'Alla' },
                          { value: 'Enkel', label: 'Enkel' },
                          { value: 'Medel', label: 'Medel' },
                          { value: 'Avancerad', label: 'Avancerad' },
                        ]}
                      />
                    </Flex>

                    <Flex className="flex-1" style={{ minWidth: '200px' }} gap="2">
                      <Text size="sm" weight="medium" color="secondary" className="self-center w-24">
                        Max tid (min)
                      </Text>
                      <Input
                        type="number"
                        placeholder="t.ex. 30"
                        value={searchParams.max_time_minutes ?? ''}
                        onChange={(e) =>
                          handleParamChange('max_time_minutes', e.target.value ? parseInt(e.target.value) : undefined)
                        }
                        size="sm"
                      />
                    </Flex>

                    <Flex className="flex-1" style={{ minWidth: '200px' }} gap="2">
                      <Text size="sm" weight="medium" color="secondary" className="self-center w-24">
                        Min betyg
                      </Text>
                      <Select
                        value={searchParams.min_rating !== undefined ? String(searchParams.min_rating) : ''}
                        onChange={(value) => handleParamChange('min_rating', value || undefined)}
                        placeholder="Alla"
                        options={[
                          { value: '', label: 'Alla' },
                          { value: '4.5', label: '4.5+' },
                          { value: '4', label: '4+' },
                          { value: '3.5', label: '3.5+' },
                          { value: '3', label: '3+' },
                        ]}
                      />
                    </Flex>

                    <Flex className="flex-1" style={{ minWidth: '200px' }} gap="2">
                      <Text size="sm" weight="medium" color="secondary" className="self-center w-24">
                        Kostpreferens
                      </Text>
                      <Select
                        value={searchParams.special_diet?.[0] ?? ''}
                        onChange={(value) => handleParamChange('special_diet', value ? [value] : undefined)}
                        placeholder="Alla"
                        options={[
                          { value: '', label: 'Alla' },
                          { value: 'vegetariskt (lakto-ovo)', label: 'Vegetariskt (lakto-ovo)' },
                          { value: 'Veganskt', label: 'Veganskt' },
                          { value: 'Glutenfritt', label: 'Glutenfritt' },
                          { value: 'Laktosfritt', label: 'Laktosfritt' },
                          { value: 'Mjölkproteinfritt', label: 'Mjölkproteinfritt' },
                          { value: 'Äggfritt', label: 'Äggfritt' },
                          { value: 'Nötfritt', label: 'Nötfritt' },
                        ]}
                      />
                    </Flex>

                    <Flex className="flex-1" style={{ minWidth: '200px' }} gap="2">
                      <Text size="sm" weight="medium" color="secondary" className="self-center w-24">
                        Måste innehålla (ALLA)
                      </Text>
                      <Input
                        type="text"
                        placeholder='t.ex. kyckling, Middag — eller ingredients: lax'
                        value={typeof searchParams.must === 'string' ? searchParams.must : (searchParams.must ?? []).map((c) => c.value).join(', ')}
                        onChange={(e) => handleParamChange('must', e.target.value || undefined)}
                        size="sm"
                      />
                    </Flex>

                    <Flex className="flex-1" style={{ minWidth: '200px' }} gap="2">
                      <Text size="sm" weight="medium" color="secondary" className="self-center w-24">
                        Minst en av (OR)
                      </Text>
                      <Input
                        type="text"
                        placeholder='t.ex. lax, torsk'
                        value={typeof searchParams.should === 'string' ? searchParams.should : (searchParams.should ?? []).map((c) => c.value).join(', ')}
                        onChange={(e) => handleParamChange('should', e.target.value || undefined)}
                        size="sm"
                      />
                    </Flex>

                    <Flex className="flex-1" style={{ minWidth: '200px' }} gap="2">
                      <Text size="sm" weight="medium" color="secondary" className="self-center w-24">
                        Utan (aldrig)
                      </Text>
                      <Input
                        type="text"
                        placeholder='t.ex. ingredients: svamp'
                        value={typeof searchParams.must_not === 'string' ? searchParams.must_not : (searchParams.must_not ?? []).map((c) => (c.field ? `${c.field}: ${c.value}` : c.value)).join(', ')}
                        onChange={(e) => handleParamChange('must_not', e.target.value || undefined)}
                        size="sm"
                      />
                    </Flex>

                    {/* Filter semantics info */}
                    <Flex className="flex-1" style={{ minWidth: '300px' }} gap="2">
                      <Text size="xs" color="secondary" className="self-center">
                        Semantik: Måste=ALLA, Minst en=OR, Utan=aldrig. Specialkost är en etikett — kontrollera alltid hela ingredienslistan vid allergi.
                      </Text>
                    </Flex>

                    <Flex className="flex-1" style={{ minWidth: '200px' }} gap="2">
                      <Text size="sm" weight="medium" color="secondary" className="self-center w-24">
                        Max resultat
                      </Text>
                      <Select
                        value={searchParams.limit !== undefined ? String(searchParams.limit) : ''}
                        onChange={(value) => handleParamChange('limit', value ? parseInt(typeof value === 'string' ? value : value.value) : undefined)}
                        placeholder="10"
                        options={[
                          { value: '', label: '10' },
                          { value: '5', label: '5' },
                          { value: '10', label: '10' },
                          { value: '20', label: '20' },
                          { value: '50', label: '50' },
                        ]}
                      />
                    </Flex>
                  </Flex>
                )}
              </div>
            </form>
          </CardContent>
        </Card>

        {/* Error Display */}
        {(error || lastError) && (
          <Alert color="danger" className="mb-4" title={error || lastError || ''} />
        )}

        {/* Results */}
        <div className="mb-4">
          <Flex align="center" justify="space-between" wrap="wrap" gap="2">
            <Text weight="medium" size="lg">
              {filteredCount > 0
                ? countIsPartial
                  ? `Visar ${recipes.length} av ${filteredCount} träffar i hämtad sida (katalogen kan ha fler)`
                  : `Visar ${recipes.length} av ${filteredCount} recept`
                : 'Inga recept hittades'}
            </Text>
            {pendingSearch && pendingSearch.query && (
              <Button variant="ghost" size="sm" color="secondary" onClick={() => performSearch(pendingSearch)}>
                Uppdatera
              </Button>
            )}
          </Flex>
        </div>

        {recipes.length > 0 ? (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {recipes.map((recipe) => (
              <Card key={recipe.id ?? recipe.recipe_id ?? recipe.name} className={`recipe-card h-full ${getRecipeTheme(recipe.categories)}`}>
                {(recipe.image ?? recipe.image_url) && (
                  <div className="relative h-40 w-full overflow-hidden rounded-t-lg">
                    <img
                      src={recipe.image ?? recipe.image_url}
                      alt={recipe.name}
                      className="w-full h-full object-cover transition-transform duration-300 hover:scale-105"
                      loading="lazy"
                    />
                    {recipe.rating !== undefined && recipe.rating !== null && recipe.rating > 0 && (
                      <div className="absolute bottom-2 right-2 bg-white/90 backdrop-blur-sm rounded-full px-2 py-1 text-xs font-medium flex items-center gap-1">
                        <Icon name="star" size={12} className="text-warning" />
                        {recipe.rating.toFixed(1)}
                      </div>
                    )}
                  </div>
                )}
                <CardContent className="p-4 flex flex-col flex-1">
                  <Flex align="flex-start" justify="space-between" gap="2" className="mb-2">
                    <CardTitle className="text-base line-clamp-2 flex-1">{recipe.name}</CardTitle>
                  </Flex>
                  {recipe.description && (
                    <CardDescription className="text-sm line-clamp-3 mb-3 flex-1">{recipe.description}</CardDescription>
                  )}
                  <Flex gap="2" wrap="wrap" className="mb-3">
                    {(recipe.cooking_time_minutes ?? recipe.cooking_time) !== undefined && (recipe.cooking_time_minutes ?? recipe.cooking_time) !== '' && (
                      <Badge variant="soft" color="secondary" size="sm">
                        <Icon name="clock" size={12} className="mr-1" />
                        {typeof recipe.cooking_time === 'string' && recipe.cooking_time.trim() ? recipe.cooking_time : `${recipe.cooking_time_minutes} min`}
                      </Badge>
                    )}
                    {recipe.difficulty && (
                      <Badge variant="soft" color="secondary" size="sm">
                        {recipe.difficulty}
                      </Badge>
                    )}
                    {recipe.servings !== undefined && recipe.servings !== '' && (
                      <Badge variant="soft" color="secondary" size="sm">
                        <Icon name="users" size={12} className="mr-1" />
                        {recipe.servings} portioner
                      </Badge>
                    )}
                    {recipe.rating !== undefined && recipe.rating !== null && recipe.rating > 0 && !(recipe.image ?? recipe.image_url) && (
                      <Badge variant="soft" color="secondary" size="sm">
                        <Icon name="star" size={12} className="mr-1 text-warning" />
                        {recipe.rating.toFixed(1)}
                      </Badge>
                    )}
                  </Flex>
                  {recipe.categories && recipe.categories.length > 0 && (
                    <Flex gap="1" wrap="wrap" className="mb-3">
                      {recipe.categories.slice(0, 3).map((cat: string, idx: number) => (
                        <Badge key={idx} variant="soft" color="secondary" size="sm">
                          {cat}
                        </Badge>
                      ))}
                      {recipe.categories.length > 3 && (
                        <Badge variant="soft" color="secondary" size="sm">
                          +{recipe.categories.length - 3} fler
                        </Badge>
                      )}
                    </Flex>
                  )}
                  <Flex gap="2" className="w-full mt-auto">
                    <Button
                      color="primary"
                      variant="solid"
                      size="sm"
                      className="flex-1"
                      onClick={() => {
                        window.parent.postMessage(
                          {
                            type: 'tool-input',
                            tool: 'get_recipe',
                            arguments: { recipe_id: recipe.id ?? recipe.recipe_id },
                          },
                          '*'
                        );
                      }}
                    >
                      Visa recept
                    </Button>
                    {recipe.url && (
                      <Button
                        color="secondary"
                        variant="outline"
                        size="sm"
                        onClick={() => window.open(recipe.url, '_blank', 'noopener')}
                      >
                        Coop.se
                      </Button>
                    )}
                  </Flex>
                </CardContent>
              </Card>
            ))}
          </div>
        ) : (
          <div className="text-center py-12">
            <Icon name="bookOpen" size={48} className="mx-auto mb-4 text-muted" />
            <Text size="lg" color="secondary" weight="medium">
              {searchParams.query ? 'Inga recept matchade din sökning' : 'Sök efter recept för att se resultat'}
            </Text>
            {searchParams.query && (
              <Text size="sm" color="muted" className="mt-2">
                Prova att förändra sökorden eller filter
              </Text>
            )}
          </div>
        )}
      </div>
    </div>
  );
}