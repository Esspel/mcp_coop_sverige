import { useState, useEffect } from 'react';
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  CardDescription,
  Button,
  Badge,
  Input,
  Select,
  SelectTrigger,
  SelectValue,
  SelectContent,
  SelectItem,
  Skeleton,
  Flex,
  Text,
  Icon,
  Toast,
  ToastProvider,
  Toaster,
} from '@openai/apps-sdk-ui';

interface Recipe {
  id: number | string;
  name: string;
  description?: string;
  url: string;
  image?: string;
  rating?: number;
  cooking_time?: number;
  servings?: number;
  categories?: string[];
}

interface SearchResponse {
  total: number;
  returned: number;
  items: Recipe[];
  categories: string[];
}

interface SearchParams {
  query?: string;
  category?: string;
  meal_type?: string;
  difficulty?: string;
  max_time_minutes?: number;
  min_rating?: number;
  special_diet?: string[];
  limit?: number;
  sort_by?: string;
}

export function SearchResultsWidget() {
  const [recipes, setRecipes] = useState<Recipe[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [total, setTotal] = useState(0);
  const [searchParams, setSearchParams] = useState<SearchParams>({
    query: '',
    limit: 10,
  });
  const [categories, setCategories] = useState<string[]>([]);

  // Initialize with URL params or skybridge
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const query = params.get('query');
    if (query) {
      setSearchParams(prev => ({ ...prev, query }));
      performSearch(query);
    }

    // Listen for skybridge tool calls
    if (window.skybridge) {
      window.skybridge.onMessage((message: any) => {
        if (message.method === 'tools/call' && message.params?.name === 'search_recipes') {
          const args = message.params.arguments || {};
          setSearchParams(args);
          performSearch(args.query || '', args);
        }
      });
    }
  }, []);

  const performSearch = async (query: string, filters: SearchParams = {}) => {
    setLoading(true);
    setError(null);

    try {
      // Call MCP tool via skybridge
      const result = await callTool('search_recipes', {
        query,
        ...filters,
      });

      if (result?.items) {
        setRecipes(result.items);
        setTotal(result.total || result.items.length);
        if (result.categories) {
          setCategories(result.categories);
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sökning misslyckades');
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
            window.skybridge?.onMessage(handler); // Remove listener
            if (msg.error) reject(new Error(msg.error.message));
            else resolve(msg.result);
          }
        };
        window.skybridge.onMessage(handler);
        window.skybridge.send(message);
      });
    }

    // Fallback for standalone mode
    throw new Error('No skybridge connection');
  };

  const handleRecipeClick = (recipeId: number | string) => {
    // Navigate to recipe detail
    const url = new URL('/ui/recipe-detail', window.location.origin);
    url.searchParams.set('recipe_id', String(recipeId));
    window.location.href = url.toString();

    // Update model context
    if (window.skybridge) {
      const recipe = recipes.find(r => r.id === recipeId);
      if (recipe) {
        window.skybridge.send({
          jsonrpc: '2.0',
          method: 'ui/update-model-context',
          params: {
            context: {
              selectedRecipe: {
                id: recipe.id,
                name: recipe.name,
                url: recipe.url,
                image: recipe.image,
              },
            },
          },
        });
      }
    }
  };

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    if (searchParams.query?.trim()) {
      performSearch(searchParams.query.trim(), searchParams);
    }
  };

  if (loading) {
    return (
      <div className="widget-container">
        <Flex direction="column" gap="4" className="p-4">
          <Skeleton className="h-8 w-64" />
          <Flex gap="4" className="flex-wrap">
            <Skeleton className="h-10 w-64" />
            <Skeleton className="h-10 w-48" />
            <Skeleton className="h-10 w-48" />
            <Skeleton className="h-10 w-48" />
          </Flex>
        </Flex>
        <Flex direction="column" gap="4" className="p-4">
          {[...Array(4)].map((_, i) => (
            <Card key={i} className="recipe-card">
              <Skeleton className="recipe-card-image" />
              <CardContent className="p-4 flex-1 flex flex-col">
                <Skeleton className="h-6 w-3/4 mb-2" />
                <Flex gap="3" className="flex-wrap text-xs text-muted">
                  <Skeleton className="h-4 w-24" />
                  <Skeleton className="h-4 w-20" />
                  <Skeleton className="h-4 w-20" />
                  <Skeleton className="h-4 w-20" />
                </Flex>
                <Skeleton className="h-4 w-full mt-2 mb-4" />
                <Skeleton className="h-4 w-1/2 mt-auto" />
              </CardContent>
            </Card>
          ))}
        </Flex>
      </div>
    );
  }

  return (
    <div className="widget-container">
      <ToastProvider>
        <div className="p-4">
          <Flex direction="column" gap="4" className="mb-6">
            <Flex direction="column" gap="2">
              <Text as="h1" weight="bold" size="2xl" color="primary">
                Sök recept
              </Text>
              <Text size="sm" color="secondary">
                {total > 0 ? `${total} recept hittade, visar ${recipes.length}` : 'Inga recept hittades'}
              </Text>
            </Flex>

            <form onSubmit={handleSearch} className="flex gap-2 flex-wrap">
              <Input
                placeholder="Sök recept (t.ex. pannkakor, tacos, lasagne)..."
                value={searchParams.query || ''}
                onChange={(e) => setSearchParams(prev => ({ ...prev, query: e.target.value }))}
                className="flex-1 min-w-[200px]"
              />
              <Button type="submit" disabled={loading}>
                {loading ? 'Söker...' : 'Sök'}
              </Button>
            </form>

            <Flex gap="2" className="flex-wrap">
              <Select
                value={searchParams.category || ''}
                onValueChange={(value) => setSearchParams(prev => ({ ...prev, category: value || undefined }))}
              >
                <SelectTrigger className="w-[180px]">
                  <SelectValue placeholder="Kategori" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="">Alla kategorier</SelectItem>
                  {categories.map(cat => (
                    <SelectItem key={cat} value={cat}>{cat}</SelectItem>
                  ))}
                </SelectContent>
              </Select>

              <Select
                value={searchParams.meal_type || ''}
                onValueChange={(value) => setSearchParams(prev => ({ ...prev, meal_type: value || undefined }))}
              >
                <SelectTrigger className="w-[180px]">
                  <SelectValue placeholder="Måltidstyp" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="">Alla måltider</SelectItem>
                  <SelectItem value="Middag">Middag</SelectItem>
                  <SelectItem value="Frukost">Frukost</SelectItem>
                  <SelectItem value="Brunch">Brunch</SelectItem>
                  <SelectItem value="Efterrätt">Efterrätt</SelectItem>
                  <SelectItem value="Lunch">Lunch</SelectItem>
                </SelectContent>
              </Select>

              <Select
                value={searchParams.difficulty || ''}
                onValueChange={(value) => setSearchParams(prev => ({ ...prev, difficulty: value || undefined }))}
              >
                <SelectTrigger className="w-[160px]">
                  <SelectValue placeholder="Svårighet" />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="">Alla</SelectItem>
                  <SelectItem value="Enkel">Enkel</SelectItem>
                  <SelectItem value="Snabb">Snabb</SelectItem>
                  <SelectItem value="Medel">Medel</SelectItem>
                  <SelectItem value="Avancerad">Avancerad</SelectItem>
                </SelectContent>
              </Select>
            </Flex>
          </Flex>

          {error && (
            <Toast variant="destructive" open onOpenChange={() => setError(null)}>
              <Toast.Title>Fel</Toast.Title>
              <Toast.Description>{error}</Toast.Description>
            </Toast>
          )}

          {recipes.length === 0 && !loading && !error && (
            <div className="empty-state">
              <Icon name="search" size={64} className="text-muted" style={{ opacity: 0.5 }} />
              <Text as="h2" weight="medium" size="lg" color="secondary" className="mt-4">
                Inga recept hittades
              </Text>
              <Text size="sm" color="muted" className="mt-2 max-w-xs">
                Din sökning gav inga träffar. Prova att ändra sökord eller filter.
              </Text>
            </div>
          )}

          <Flex direction="column" gap="4" className="flex-1">
            <Flex gap="4" className="flex-wrap">
              {recipes.map(recipe => (
                <Card
                  key={recipe.id}
                  className="recipe-card"
                  onClick={() => handleRecipeClick(recipe.id)}
                  style={{ cursor: 'pointer' }}
                >
                  <img
                    className="recipe-card-image"
                    src={recipe.image || 'data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHdpZHRoPSIyODAiIGhlaWdodD0iMjEwIiB2aWV3Qm94PSIwIDAgMjgwIDIxMCI+PHJlY3Qgd2lkdGg9IjI4MCIgaGVpZ2h0PSIyMTAiIGZpbGw9IiNGMUQ1QUQiLz48dGV4dCB4PSIxNDAiIHk9IjEwNSIgZm9udC1mYW1pbHk9InNhbnMtc2VyaWYiIGZvbnQtc2l6ZT0iMTQiIGZpbGw9IiM4QTg0N0UiIHRleHQtYW5jaG9yPSJtaWRkbGUiIGRvbWluYW50LWJhc2VsaW5lPSJtaWRkbGUiPkJpbGRlcmJpZGVuPC90ZXh0Pjwvc3ZnPg=='}
                    alt={recipe.name}
                    loading="lazy"
                  />
                  <CardContent className="p-4 flex-1 flex flex-col">
                    <CardTitle className="recipe-card-title">{recipe.name}</CardTitle>
                    <Flex gap="3" className="flex-wrap recipe-card-meta">
                      {recipe.rating && (
                        <Flex gap="1" className="recipe-card-meta-item">
                          <Icon name="star" size={14} fill="currentColor" />
                          <Text size="xs" color="muted">{recipe.rating.toFixed(1)}</Text>
                        </Flex>
                      )}
                      {recipe.cooking_time && (
                        <Flex gap="1" className="recipe-card-meta-item">
                          <Icon name="clock" size={14} />
                          <Text size="xs" color="muted">{recipe.cooking_time} min</Text>
                        </Flex>
                      )}
                      {recipe.servings && (
                        <Flex gap="1" className="recipe-card-meta-item">
                          <Icon name="users" size={14} />
                          <Text size="xs" color="muted">{recipe.servings} pers</Text>
                        </Flex>
                      )}
                      {recipe.categories && recipe.categories.length > 0 && (
                        <Badge variant="neutral" className="recipe-card-meta-item">
                          {recipe.categories[0]}
                        </Badge>
                      )}
                    </Flex>
                    {recipe.description && (
                      <CardDescription className="recipe-card-description flex-1">
                        {recipe.description}
                      </CardDescription>
                    )}
                    <Flex justify="between" items="center" className="recipe-card-footer mt-auto">
                      <Text size="sm" color="muted">Visa recept</Text>
                      <Icon name="chevron-right" size={20} color="muted" />
                    </Flex>
                  </CardContent>
                </Card>
              ))}
            </Flex>
          </Flex>
        </div>
        <Toaster />
      </ToastProvider>
    </div>
  );
}