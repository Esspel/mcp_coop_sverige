import { useState, useEffect, useCallback } from 'react';
import {
  Button,
  Badge,
  Input,
  Icon,
  Alert,
  Card,
  CardHeader,
  CardTitle,
  CardDescription,
  CardContent,
  Flex,
  Text,
  Skeleton,
  SkeletonText,
  Select,
  Search,
} from '../lib/apps-sdk-ui';

interface SearchParams {
  query?: string;
  category?: string;
  meal_type?: string;
  difficulty?: string;
}

interface Recipe {
  id: number | string;
  name: string;
  description?: string;
  url?: string;
  image?: string;
}

interface SearchResultData {
  items: Recipe[];
  total: number;
  categories?: string[];
}

interface SearchResultsWidgetProps {
  initialArgs?: SearchParams;
  initialResult?: SearchResultData;
}

export function SearchResultsWidget({ initialArgs, initialResult }: SearchResultsWidgetProps) {
  const [recipes, setRecipes] = useState<Recipe[]>(initialResult?.items ?? []);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [total, setTotal] = useState(initialResult?.total ?? 0);
  const [categories, setCategories] = useState<string[]>(initialResult?.categories ?? []);
  const [searchParams, setSearchParams] = useState<SearchParams>(initialArgs ?? {});

  // Initialize from initialResult on mount
  useEffect(() => {
    if (initialResult) {
      setRecipes(initialResult.items);
      setTotal(initialResult.total);
      if (initialResult.categories) {
        setCategories(initialResult.categories);
      }
    }
  }, [initialResult]);

  // Initialize from initialArgs on mount
  useEffect(() => {
    if (initialArgs) {
      setSearchParams(initialArgs);
    }
  }, [initialArgs]);

  const performSearch = useCallback(async (query: string, params: SearchParams = {}) => {
    setLoading(true);
    setError(null);

    try {
      // The actual tool call is made by the host; we just update our local state
      // to reflect the new search parameters. The host will send a new tool-input
      // notification with the updated args, and then a tool-result notification.
      // For now, we just update our local state for the search form.
      setSearchParams(prev => ({ ...prev, query, ...params }));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sökning misslyckades');
    } finally {
      setLoading(false);
    }
  }, []);

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    const formData = new FormData(e.currentTarget as HTMLFormElement);
    const query = formData.get('query') as string;
    if (query) {
      performSearch(query, searchParams);
    }
  };

  if (error) {
    return (
      <div className="widget-container">
        <Alert color="danger" variant="soft" title="Fel" description={error} className="mb-4" />
      </div>
    );
  }

  return (
    <div className="widget-container">
      <div className="search-results">
        <Card className="search-form-card mb-4">
          <CardContent className="p-4">
            <form onSubmit={handleSearch} className="search-form">
              <Flex gap="3" className="flex-wrap items-end">
                <Flex gap="2" flex="1" className="min-w-[280px]">
                  <Icon name="search" size={20} className="text-muted flex-shrink-0 mt-1" />
                  <Input
                    name="query"
                    placeholder="Sök recept... (t.ex. 'tacos', 'pasta', 'kyckling')"
                    value={searchParams.query ?? ''}
                    onChange={(e) => setSearchParams(prev => ({ ...prev, query: e.target.value }))}
                    className="flex-1"
                  />
                </Flex>

                <Flex gap="2" className="flex-wrap">
                  <Select
                    value={searchParams.category ?? ''}
                    onChange={(option: { value: string; label: string }) => setSearchParams(prev => ({ ...prev, category: option.value || undefined }))}
                    options={[{ value: '', label: 'Alla kategorier' }, ...categories.map(cat => ({ value: cat, label: cat }))]}
                    placeholder="Kategori"
                    block={false}
                  />
                  <Select
                    value={searchParams.meal_type ?? ''}
                    onChange={(option: { value: string; label: string }) => setSearchParams(prev => ({ ...prev, meal_type: option.value || undefined }))}
                    options={[
                      { value: '', label: 'Alla måltider' },
                      ...['Vegetariskt', 'Veganskt', 'Kött', 'Fisk', 'Kyckling', 'Snabbmat'].map(
                        meal => ({ value: meal, label: meal })
                      )
                    ]}
                    placeholder="Måltidstyp"
                    block={false}
                  />
                  <Select
                    value={searchParams.difficulty ?? ''}
                    onChange={(option: { value: string; label: string }) => setSearchParams(prev => ({ ...prev, difficulty: option.value || undefined }))}
                    options={[
                      { value: '', label: 'Alla' },
                      { value: 'Enkel', label: 'Enkel' },
                      { value: 'Snabb', label: 'Snabb' },
                      { value: 'Medel', label: 'Medel' },
                      { value: 'Avancerad', label: 'Avancerad' }
                    ]}
                    placeholder="Svårighet"
                    block={false}
                  />
                </Flex>

                <Button type="submit" disabled={loading} color="primary">
                  {loading ? 'Söker...' : 'Sök'}
                </Button>
              </Flex>
            </form>
          </CardContent>
        </Card>

        {loading && (
          <div className="skeleton-results">
            {[...Array(5)].map((_, i) => (
              <Card key={i} className="recipe-card skeleton-card mb-3">
                <CardContent className="p-4">
                  <Flex gap="4">
                    <Skeleton width={120} height={120} className="rounded-lg flex-shrink-0" />
                    <Flex direction="column" gap="2" flex="1">
                      <SkeletonText width="60%" />
                      <SkeletonText width="40%" />
                      <SkeletonText width="80%" />
                    </Flex>
                  </Flex>
                </CardContent>
              </Card>
            ))}
          </div>
        )}

        {!loading && recipes.length > 0 && (
          <div className="results-header mb-3">
            <Text weight="medium" size="lg" color="primary">
              {total} recept hittades
            </Text>
          </div>
        )}

        {!loading && recipes.length === 0 && !searchParams.query && (
          <div className="empty-state" style={{ textAlign: 'center', padding: '48px 24px' }}>
            <Search width={64} height={64} className="text-muted" style={{ opacity: 0.5, marginBottom: '16px' }} />
            <Text weight="medium" size="lg" color="primary" className="mb-2">
              Sök efter recept
            </Text>
            <Text size="sm" color="secondary">
              Skriv in sökord ovan för att hitta recept från Coop
            </Text>
          </div>
        )}

        {!loading && recipes.length === 0 && searchParams.query && (
          <div className="empty-state" style={{ textAlign: 'center', padding: '48px 24px' }}>
            <Icon name="search" size={64} className="text-muted" style={{ opacity: 0.5, marginBottom: '16px' }} />
            <Text weight="medium" size="lg" color="primary" className="mb-2">
              Inga recept hittades
            </Text>
            <Text size="sm" color="secondary">
              Försök med andra sökord eller justera filter
            </Text>
          </div>
        )}

        {!loading && recipes.length > 0 && (
          <div className="recipe-grid">
            {recipes.map((recipe) => (
              <Card key={recipe.id} className="recipe-card mb-3">
                <CardContent className="p-4">
                  <Flex gap="4" onClick={() => window.open(recipe.url || '#', '_blank')} style={{ cursor: 'pointer' }}>
                    {recipe.image && (
                      <img
                        src={recipe.image}
                        alt={recipe.name}
                        width={120}
                        height={120}
                        className="rounded-lg flex-shrink-0 object-cover"
                        style={{ width: '120px', height: '120px' }}
                        loading="lazy"
                      />
                    )}
                    <Flex direction="column" gap="2" flex="1" minWidth={0}>
                      <Text weight="semibold" size="md" color="primary" className="truncate">
                        {recipe.name}
                      </Text>
                      {recipe.description && (
                        <Text size="sm" color="secondary" className="line-clamp-2">
                          {recipe.description}
                        </Text>
                      )}
                      <Flex gap="2" className="flex-wrap">
                        {recipe.categories && recipe.categories.map((cat: string, idx: number) => (
                          <Badge key={idx} variant="soft" color="secondary" size="sm">
                            {cat}
                          </Badge>
                        ))}
                      </Flex>
                    </Flex>
                  </Flex>
                </CardContent>
              </Card>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}