import { useState, useEffect } from 'react';
import {
  Button,
  Icon,
  ExclamationMarkCircle,
  Card,
  CardContent,
  Flex,
  Text,
  Table,
  TableHeader,
  TableBody,
  TableRow,
  TableCell,
  TableHead,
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
  const [comparisonData, setComparisonData] = useState<ComparisonResult | null>(initialResult ?? null);
  const [loading, setLoading] = useState(!initialResult);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (initialResult) {
      setComparisonData(initialResult);
      setLoading(false);
    }
  }, [initialResult]);

  if (loading && !comparisonData) {
    return (
      <div className="widget-container">
        <div className="comparison-skeleton">
          {[...Array(3)].map((_, i) => (
            <Card key={i} className="skeleton-card mb-4">
              <CardContent className="p-4">
                <div className="skeleton-text" style={{ width: '40%', height: '24px', marginBottom: '16px' }} />
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead><div className="skeleton-text" style={{ width: '80%' }} /></TableHead>
                      <TableHead><div className="skeleton-text" style={{ width: '60%' }} /></TableHead>
                      <TableHead><div className="skeleton-text" style={{ width: '60%' }} /></TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {[...Array(5)].map((_, rowIdx) => (
                      <TableRow key={rowIdx}>
                        <TableCell><div className="skeleton-text" style={{ width: '80%' }} /></TableCell>
                        <TableCell><div className="skeleton-text" style={{ width: '60%' }} /></TableCell>
                        <TableCell><div className="skeleton-text" style={{ width: '60%' }} /></TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>
          ))}
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="widget-container">
        <Card className="error-card">
          <CardContent className="p-6 text-center">
            <ExclamationMarkCircle width={48} height={48} className="text-muted mx-auto" style={{ opacity: 0.6, marginBottom: '16px' }} />
            <Text weight="medium" size="lg" color="primary" className="mb-2">
              Kunde inte jämföra recept
            </Text>
            <Text size="sm" color="secondary">{error}</Text>
          </CardContent>
        </Card>
      </div>
    );
  }

  if (!comparisonData || !comparisonData.recipes || comparisonData.recipes.length === 0) {
    return (
      <div className="widget-container">
        <Card className="empty-card">
          <CardContent className="p-6 text-center">
            <ExclamationMarkCircle width={48} height={48} className="text-muted mx-auto" style={{ opacity: 0.6, marginBottom: '16px' }} />
            <Text weight="medium" size="lg" color="primary" className="mb-2">
              Inga recept att jämföra
            </Text>
            <Text size="sm" color="secondary">
              Välj recept att jämföra från sökresultaten
            </Text>
          </CardContent>
        </Card>
      </div>
    );
  }

  const recipes = comparisonData.recipes;
  const comparison = comparisonData.comparison;

  // Prepare table columns - one for each recipe
  const columns = [
    { key: 'attribute', header: 'Egenskap' },
    ...recipes.map((recipe, idx) => ({
      key: `recipe-${idx}`,
      header: recipe.name,
      recipe,
    })),
  ];

  // Build comparison rows
  const comparisonRows = [
    { attribute: 'Portioner', key: 'servings', format: (v: any) => v ? `${v} portioner` : '–' },
    { attribute: 'Total tid', key: 'total_time', format: (v: any) => v ? `${v} min` : '–' },
    { attribute: 'Tillagningstid', key: 'cook_time', format: (v: any) => v ? `${v} min` : '–' },
    { attribute: 'Förberedelse', key: 'prep_time', format: (v: any) => v ? `${v} min` : '–' },
    { attribute: 'Betyg', key: 'rating', format: (v: any) => v !== undefined ? `${v.toFixed(1)}/5` : '–' },
    { attribute: 'Antal ingredienser', key: 'ingredients_count', format: (v: any) => v ? `${v}` : '–' },
    { attribute: 'Protein (g)', key: 'nutrition.protein_gram', format: (v: any) => v !== undefined ? `${v}g` : '–' },
    { attribute: 'Kolhydrater (g)', key: 'nutrition.carb_gram', format: (v: any) => v !== undefined ? `${v}g` : '–' },
    { attribute: 'Fett (g)', key: 'nutrition.fat_gram', format: (v: any) => v !== undefined ? `${v}g` : '–' },
    { attribute: 'Kategorier', key: 'categories', format: (v: any) => Array.isArray(v) ? v.join(', ') : '–' },
  ];

  return (
    <div className="widget-container">
      <div className="recipe-comparison">
        <CardTitle className="comparison-title mb-4">Jämförelse av {recipes.length} recept</CardTitle>

        {recipes.length > 0 && (
          <div className="comparison-header mb-4">
            {recipes.map((recipe, idx) => (
              <div key={idx} className="comparison-recipe-card" style={{ flex: 1, minWidth: '200px' }}>
                {recipe.image && (
                  <img
                    src={recipe.image}
                    alt={recipe.name}
                    className="comparison-recipe-image"
                    loading="lazy"
                  />
                )}
                <Text weight="semibold" size="md" color="primary" className="mt-2 truncate">
                  {recipe.name}
                </Text>
                <Flex gap="2" className="flex-wrap mt-2">
                  {recipe.categories?.slice(0, 3).map((cat: string, catIdx: number) => (
                    <Badge key={catIdx} variant="soft" color="secondary" size="sm">
                      {cat}
                    </Badge>
                  ))}
                </Flex>
              </div>
            ))}
          </div>
        )}

        <div className="comparison-table-container" style={{ overflowX: 'auto' }}>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Egenskap</TableHead>
                {recipes.map((_, idx) => (
                  <TableHead key={idx}>{recipes[idx].name}</TableHead>
                ))}
              </TableRow>
            </TableHeader>
            <TableBody>
              {comparisonRows.map((row) => (
                <TableRow key={row.key}>
                  <TableCell>
                    <Text weight="medium" size="sm">{row.attribute}</Text>
                  </TableCell>
                  {recipes.map((recipe, idx) => {
                    const value = row.key.split('.').reduce((obj: any, key: string) => obj?.[key], recipe);
                    return (
                      <TableCell key={idx}>
                        <Text size="sm" color="secondary">{row.format(value)}</Text>
                      </TableCell>
                    );
                  })}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>

        {comparison?.common && Object.keys(comparison.common).length > 0 && (
          <div className="comparison-common mt-6">
            <CardTitle className="section-title mb-3">Gemensamma egenskaper</CardTitle>
            <Flex gap="4" className="flex-wrap">
              {Object.entries(comparison.common).map(([key, value]) => (
                <Badge key={key} variant="soft" color="secondary" className="common-badge">
                  {key}: {String(value)}
                </Badge>
              ))}
            </Flex>
          </div>
        )}

        {comparison?.differences && Object.keys(comparison.differences).length > 0 && (
          <div className="comparison-differences mt-6">
            <CardTitle className="section-title mb-3">Skillnader</CardTitle>
            <Flex gap="4" className="flex-wrap">
              {Object.entries(comparison.differences).map(([key, values]) => (
                <div key={key} className="difference-group">
                  <Text weight="medium" size="sm" color="primary" className="mb-1">{key}</Text>
                  <Flex gap="2" className="flex-wrap">
                    {Object.entries(values).map(([recipeName, value]) => (
                      <Badge key={recipeName} variant="soft" color="secondary" size="sm">
                        {recipeName}: {String(value)}
                      </Badge>
                    ))}
                  </Flex>
                </div>
              ))}
            </Flex>
          </div>
        )}
      </div>
    </div>
  );
}