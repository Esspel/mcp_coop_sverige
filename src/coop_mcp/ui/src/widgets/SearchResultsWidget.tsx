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
  Alert,
} from '@openai/apps-sdk-ui';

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

interface SearchResponse {
  items: Recipe[];
  total: number;
  categories?: string[];
}

export function SearchResultsWidget() {
  const [recipes, setRecipes] = useState<Recipe[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [total, setTotal] = useState(0);
  const [categories, setCategories] = useState<string[]>([]);
  const [searchParams, setSearchParams] = useState<SearchParams>({});

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const query = params.get('query');
    if (query) {
      setSearchParams(prev => ({ ...prev, query }));
      performSearch(query);
    }
  }, []);

  const performSearch = async (query: string) => {
    setLoading(true);
    setError(null);

    try {
      const result = await callTool('search_recipes', {
        query,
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

  if (error) {
    return (
      <div className="widget-container">
        <Alert variant="destructive" title="Fel" description={error} className="mb-4" />
      </div>
    );
  }

  if (recipes.length === 0 && !loading && !error) {
    return (
      <div className="widget-container">
        <div className="empty-state">
          <Icon name="search" size={64} className="text-muted" style={{ opacity: 0.5 }} />
          <Text as="h2" weight="medium" size="lg" color="secondary" className="mt-4">
            Inga recept hittades
          </Text>
          <Text size="sm" color="muted" className="mt-2 max-w-xs">
            Din sökning gav inga träffar. Prova att ändra sökord eller filter.
          </Text>
        </div>
      </div>
    );
  }

  return (
    <div className="widget-container">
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
              onChange={(e: React.ChangeEvent<HTMLInputElement>) => setSearchParams(prev => ({ ...prev, query: e.target.value }))}
              className="flex-1 min-w-[200px]"
            />
            <Button type="submit" disabled={loading}>
              {loading ? 'Söker...' : 'Sök'}
            </Button>
          </form>

          <Flex gap="2" className="flex-wrap">
            <Select
              value={searchParams.category || ''}
              onValueChange={(value: string) => setSearchParams(prev => ({ ...prev, category: value || undefined }))}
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
              onValueChange={(value: string) => setSearchParams(prev => ({ ...prev, meal_type: value || undefined }))}
            >
              <SelectTrigger className="w-[180px]">
                <SelectValue placeholder="Måltidstyp" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="">Alla måltider</SelectItem>
                {['Vegetariskt', 'Veganskt', 'Kött', 'Fisk', 'Kyckling', 'Snabbmat'].map(
                  meal => (
                    <SelectItem key={meal} value={meal}>{meal}</SelectItem>
                  )
                )}
              </SelectContent>
            </Select>

            <Select
              value={searchParams.difficulty || ''}
              onValueChange={(value: string) => setSearchParams(prev => ({ ...prev, difficulty: value || undefined }))}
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
      </div>
    </div>
  );
}

const handleSearch = (e: React.FormEvent) => {
  e.preventDefault();
};