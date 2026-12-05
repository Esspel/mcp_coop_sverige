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
  Table,
  TableHeader,
  TableBody,
  TableRow,
  TableCell,
  TableHead,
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

export function RecipeComparisonWidget() {
  const [comparisonData, setComparisonData] = useState<ComparisonResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const idsParam = params.get('ids');
    if (idsParam) {
      const recipeIds = idsParam.split(',').map(id => parseInt(id.trim(), 10)).filter(id => !isNaN(id));
      compareRecipes(recipeIds);
    }

    // Listen for skybridge tool calls
    if (window.skybridge) {
      window.skybridge.onMessage((message: any) => {
        if (message.method === 'tools/call' && message.params?.name === 'compare_recipes') {
          const args = message.params.arguments || {};
          if (args.recipe_ids) {
            compareRecipes(args.recipe_ids);
          } else if (args.urls) {
            compareRecipesByUrl(args.urls);
          }
        }
      });
    }
  }, []);

  const compareRecipes = async (ids: number[]) => {
    setLoading(true);
    setError(null);

    try {
      const result = await callTool('compare_recipes', { recipe_ids: ids });
      if (result) {
        setComparisonData(result);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Jämförelse misslyckades');
    } finally {
      setLoading(false);
    }
  };

  const compareRecipesByUrl = async (urls: string[]) => {
    setLoading(true);
    setError(null);

    try {
      const result = await callTool('compare_recipes', { urls });
      if (result) {
        setComparisonData(result);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Jämförelse misslyckades');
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

  if (loading && !comparisonData) {
    return (
      <div className="widget-container">
        <div className="loading-skeleton p-6">
          <div className="skeleton-title" style={{ width: '50%', marginBottom: '16px' }} />
          <div className="skeleton-text" style={{ width: '40%' }} />
          <div className="skeleton-text" style={{ width: '100%' }} />
          <div className="skeleton-text" style={{ width: '80%' }} />
          <div className="skeleton-text" style={{ width: '60%' }} />
          <div className="skeleton-text" style={{ width: '100%' }} />
          <div className="skeleton-text" style={{ width: '70%' }} />
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="widget-container">
        <div className="error-state" style={{ textAlign: 'center', padding: '48px 24px' }}>
          <Icon name="alert-circle" size={48} className="text-muted" style={{ opacity: 0.6, marginBottom: '16px' }} />
          <Text as="h2" weight="medium" size="lg" color="primary" className="mb-2">
            Kunde inte ladda jämförelse
          </Text>
          <Text size="sm" color="secondary" className="mb-4">
            {error}
          </Text>
          <Button onClick={() => window.location.reload()}>Försök igen</Button>
        </div>
      </div>
    );
  }

  if (!comparisonData || !comparisonData.recipes || comparisonData.recipes.length === 0) {
    return (
      <div className="widget-container">
        <div className="error-state" style={{ textAlign: 'center', padding: '48px 24px' }}>
          <Text as="h2" weight="medium" size="lg" color="primary" className="mb-2">
            Inga recept att jämföra
          </Text>
          <Text size="sm" color="secondary" className="mb-4">
            Välj minst två recept att jämföra.
          </Text>
        </div>
      </div>
    );
  }

  const recipes = comparisonData.recipes;
  const total = comparisonData.total || recipes.length;
  const comparison = comparisonData.comparison || { common: {}, differences: {} };

  const headerRow = (
    <TableRow>
      <TableHead></TableHead>
      {recipes.map(recipe => (
        <TableCell key={recipe.id} className="value-col">
          {recipe.image && (
            <img
              src={recipe.image}
              alt={recipe.name}
              loading="lazy"
              style={{ width: '80px', height: '60px', objectFit: 'cover', borderRadius: 'var(--radius-sm)', background: 'var(--color-bg-tertiary)' }}
            />
          )}
          <div style={{ marginTop: '8px', fontWeight: '600', color: 'var(--color-text-primary)' }}>
            {recipe.name || 'Okänt recept'}
          </div>
        </TableCell>
      ))}
    </TableRow>
  );

  const recipeRows = [
    { key: 'servings', label: 'Portioner' },
    { key: 'cook_time', label: 'Tillagningstid' },
    { key: 'prep_time', label: 'Förberedelsetid' },
    { key: 'total_time', label: 'Total tid' },
    { key: 'ingredients_count', label: 'Antal ingredienser' },
    { key: 'categories', label: 'Kategorier' },
  ].map(row => {
    const values = recipes.map(r => {
      const val = r[row.key];
      if (val === null || val === undefined) return <Text className="not-available">Ej tillgängligt</Text>;
      if (Array.isArray(val)) return <Text>{val.join(', ')}</Text>;
      return <Text>{String(val)}</Text>;
    });

    const allSame = values.every((v, i) => {
      if (i === 0) return true;
      const text1 = values[0]?.props?.children;
      const text2 = v?.props?.children;
      return text1 === text2;
    });
    const hasMissing = values.some(v => v?.props?.children === 'Ej tillgängligt');
    const rowClass = allSame && !hasMissing ? 'common-row' : 'difference-row';

    return (
      <TableRow key={row.key} className={rowClass}>
        <TableCell className="recipe-name-col">{row.label}</TableCell>
        {values.map((v, i) => (
          <TableCell key={i} className="value-col">{v}</TableCell>
        ))}
      </TableRow>
    );
  });

  const commonRows = Object.entries(comparison.common || {}).map(([label, value]) => {
    if (label === 'betyg' && typeof value === 'number') {
      return (
        <TableRow key={label} className="common-row">
          <TableCell className="recipe-name-col">{label}</TableCell>
          {recipes.map(() => (
            <TableCell key={label} className="value-col">
              <Flex gap="1" className="rating-badge">
                <Icon name="star" size={14} fill="currentColor" />
                <Text size="sm">{value.toFixed(1)}</Text>
              </Flex>
            </TableCell>
          ))}
        </TableRow>
      );
    }
    return (
      <TableRow key={label} className="common-row">
        <TableCell className="recipe-name-col">{label}</TableCell>
        {recipes.map(() => (
          <TableCell key={label} className="value-col">
            <Text>{String(value)}</Text>
          </TableCell>
        ))}
      </TableRow>
    );
  });

  const differenceRows = Object.entries(comparison.differences || {}).map(([label, values]) => {
    if (label === 'betyg') {
      return (
        <TableRow key={label} className="difference-row">
          <TableCell className="recipe-name-col">{label}</TableCell>
          {recipes.map(recipe => (
            <TableCell key={recipe.name} className="value-col">
              const rating = values[recipe.name];
              {rating !== null && rating !== undefined ? (
                <Flex gap="1" className="rating-badge">
                  <Icon name="star" size={14} fill="currentColor" />
                  <Text size="sm">{rating.toFixed(1)}</Text>
                </Flex>
              ) : (
                <Text className="not-available">Ej tillgängligt</Text>
              )}
            </TableCell>
          ))}
        </TableRow>
      );
    }

    if (label === 'protein (g)' || label === 'kolhydrater (g)' || label === 'fett (g)') {
      return (
        <TableRow key={label} className="difference-row">
          <TableCell className="recipe-name-col">{label}</TableCell>
          {recipes.map(recipe => (
            <TableCell key={recipe.name} className="value-col">
              {values[recipe.name] !== null && values[recipe.name] !== undefined ? (
                <Text>{values[recipe.name]}</Text>
              ) : (
                <Text className="not-available">Ej tillgängligt</Text>
              )}
            </TableCell>
          ))}
        </TableRow>
      );
    }

    return (
      <TableRow key={label} className="difference-row">
        <TableCell className="recipe-name-col">{label}</TableCell>
        {recipes.map(recipe => (
          <TableCell key={recipe.name} className="value-col">
            {values[recipe.name] !== null && values[recipe.name] !== undefined ? (
              <Text>{String(values[recipe.name])}</Text>
            ) : (
              <Text className="not-available">Ej tillgängligt</Text>
            )}
          </TableCell>
        ))}
      </TableRow>
    );
  });

  return (
    <div className="widget-container">
      <ToastProvider>
        <div className="p-4">
          <Flex direction="column" gap="2" className="mb-6 comparison-header">
            <Text as="h1" weight="bold" size="2xl" color="primary">
              Receptjämförelse
            </Text>
            <Text size="sm" color="secondary" id="comparisonSubtitle">
              Jämförelse mellan {total} recept
            </Text>
          </Flex>

          <Card>
            <CardContent className="p-0">
              <Table className="comparison-table">
                <TableHeader>
                  {headerRow}
                </TableHeader>
                <TableBody>
                  {recipeRows}
                  {commonRows}
                  {differenceRows}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        </div>
        <Toaster />
      </ToastProvider>
    </div>
  );
}