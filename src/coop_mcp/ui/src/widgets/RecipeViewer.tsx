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
  Table,
  TableHeader,
  TableBody,
  TableRow,
  TableCell,
  TableHead,
  Separator,
} from '../lib/apps-sdk-ui';
import { useMcpTool, McpToolResult } from '../hooks/useMcpTool';
import * as Icons from '@openai/apps-sdk-ui/components/Icon';

/**
 * Unified Coop recipe viewer (single MCP App, ui://coop/recipe-viewer).
 *
 * One app shell replaces the old search/detail/compare widgets:
 * - search_recipes  -> searchable card grid (initial results if provided)
 * - get_recipe / scale_recipe -> detail view (ingredients + portion scaler)
 * - compare_recipes -> comparison table
 * Navigation between views is in-app state; calling a card or a compare
 * toggle never leaves the app. All data comes from the real MCP tools via
 * callServerTool — no mock data, no duplicated API logic in the frontend.
 */

// ---------- shared shapes (mirrors service.py normalized output) ----------

interface Recipe {
  id?: number | string;
  recipe_id?: number | string;
  external_id?: number | string;
  name: string;
  description?: string;
  url?: string;
  image?: string;
  image_url?: string;
  imageUrl?: string;
  rating?: number;
  number_of_votes?: number;
  cooking_time?: number | string;
  cooking_time_minutes?: number;
  cook_time?: number | string;
  prep_time?: number | string;
  prep_time_minutes?: number;
  total_time?: number | string;
  difficulty?: string;
  servings?: number | string;
  categories?: string[];
  ingredients?: Ingredient[];
  ingredient_groups?: IngredientGroup[];
  instructions?: string[];
  nutrition?: Nutrition;
  calories_per_serving?: number;
  climate_impact_kg?: number | null;
  ingredients_count?: number;
}

interface Ingredient {
  original_text?: string;
  name: string;
  quantity_min?: number | null;
  quantity_max?: number | null;
  unit?: string;
  prefix?: string;
  preparation?: string | null;
  scalable?: boolean;
  scaled_quantity_text?: string;
}

interface SelectOption {
  value: string;
  label: string;
}

interface IngredientGroup {
  name: string;
  ingredients: Ingredient[];
}

interface Nutrition {
  protein_gram?: number;
  carb_gram?: number;
  fat_gram?: number;
  calories_per_serving?: number;
  climate_impact_kg?: number;
  [key: string]: number | undefined;
}

interface SearchParams {
  query?: string;
  ingredients?: string[];
  category?: string;
  meal_type?: string[];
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

interface CondFilter {
  field?: string;
  value: string;
}

interface SearchResultData {
  recipes?: Recipe[];
  items?: Recipe[];
  upstream_total?: number;
  returned_count?: number;
  filtered_count?: number;
  count_is_partial?: boolean;
  total?: number;
  returned?: number;
  categories?: string[];
}

interface DetailResult extends Recipe {
  scaled_ingredients?: Ingredient[];
  scaled_ingredient_groups?: IngredientGroup[];
  original_servings?: number;
  target_servings?: number;
}

interface ComparisonResult {
  recipes: Recipe[];
  count?: number;
  errors?: Array<{ recipe_id?: number | string; error?: string }>;
  comparison?: {
    common: Record<string, unknown>;
    differences: Record<string, Record<string, unknown>>;
  };
}

interface FilterMetadata {
  categories?: string[];
  meal_types?: string[];
  difficulties?: string[];
  special_diets?: string[];
  cooking_time_bins?: string[];
  [key: string]: string[] | undefined;
}

// ---------- helpers ----------

const recipeKey = (r: Recipe): string => String(r.external_id ?? r.recipe_id ?? r.id ?? r.name);
const recipeImage = (r: Recipe): string | undefined => r.image ?? r.image_url ?? r.imageUrl;

function resultRecipes(data: SearchResultData): Recipe[] {
  const list = data.recipes ?? data.items ?? [];
  const seen = new Set<string>();
  return list.filter((r) => {
    const key = recipeKey(r);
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
    // plain comma-separated values
  }
  return trimmed
    .split(',')
    .map((v) => v.trim())
    .filter(Boolean)
    .map((value) =>
      /^ingredients?:/i.test(value)
        ? { field: 'ingredients', value: value.replace(/^ingredients?:\s*/i, '').trim() }
        : { value },
    );
}

/** rating 0/null/absent = unrated, never a shown zero score. */
const rated = (r: Recipe): number | undefined =>
  typeof r.rating === 'number' && r.rating > 0 ? r.rating : undefined;

const present = <T,>(v: T | null | undefined | ''): v is T => v !== undefined && v !== null && v !== '';

function formatTime(minutes?: number | string | null): string {
  if (!present(minutes)) return '—';
  if (typeof minutes === 'string') return minutes;
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return h > 0 ? `${h}h ${m}min` : `${m}min`;
}

const totalTimeOf = (r: Recipe) => r.total_time ?? r.cooking_time_minutes ?? r.cook_time;
const cookTimeOf = (r: Recipe) => r.cooking_time_minutes ?? r.cook_time ?? r.cooking_time;
const prepTimeOf = (r: Recipe) => r.prep_time ?? r.prep_time_minutes;
const caloriesOf = (r: Recipe) => r.nutrition?.calories_per_serving ?? r.calories_per_serving;

/** Climate impact per serving (kg CO₂e); only when Coop serves a value > 0. */
const climateOf = (r: Recipe): number | undefined => {
  const v = r.climate_impact_kg ?? r.nutrition?.climate_impact_kg;
  return typeof v === 'number' && v > 0 ? v : undefined;
};

/** Coop leaf bands (per serving): <=0.6→3 leaves, <=1.6→2, <=2.5→1, above→0. */
const climateLeaves = (kg: number): number => (kg <= 0.6 ? 3 : kg <= 1.6 ? 2 : kg <= 2.5 ? 1 : 0);

/** Swedish decimal formatting for climate values (1,4 not 1.4). */
const formatKg = (kg: number): string => kg.toFixed(1).replace('.', ',');

/** CDS leaf (stroke-based). Filled leaves use fill + stroke; muted stroke-only. */
const LeafIcon = ({ filled }: { filled: boolean }) => (
  <svg
    viewBox="0 0 24 24"
    width="16"
    height="16"
    aria-hidden="true"
    focusable="false"
    style={filled ? undefined : { opacity: 0.35 }}
  >
    <path
      d="M2 21C2 18 3.85 15.64 7.08 15C9.5 14.52 12 13 13 12M11 20C9.24406 20.0053 7.55025 19.3505 6.25452 18.1654C4.95878 16.9803 4.15577 15.3515 4.00474 13.6021C3.8537 11.8527 4.36569 10.1104 5.43915 8.72074C6.51261 7.33112 8.06913 6.3957 9.8 6.1C15.5 5 17 4.48 19 2C20 4 21 6.18 21 10C21 15.5 16.22 20 11 20Z"
      fill={filled ? 'currentColor' : 'none'}
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="square"
      strokeLinejoin="round"
    />
  </svg>
);

/** Leaves + kg CO₂e/portion, with accessible text. Renders nothing without data. */
const ClimateIndicator = ({ kg }: { kg: number | undefined }) => {
  if (kg === undefined) return null;
  const filled = climateLeaves(kg);
  return (
    <span
      role="img"
      aria-label={`Klimatpåverkan ${formatKg(kg)} kg CO₂e per portion, ${filled} av 3 blad`}
      style={{ display: 'inline-flex', alignItems: 'center', gap: 4, color: 'var(--cds-semantic-color-text-secondary, inherit)' }}
    >
      <span aria-hidden="true" style={{ display: 'inline-flex', gap: 1 }}>
        {[0, 1, 2].map((i) => (
          <LeafIcon key={i} filled={i < filled} />
        ))}
      </span>
      <span>
        {formatKg(kg)} kg CO₂e/portion
      </span>
    </span>
  );
};

/**
 * Quantity shown before the ingredient name. Numeric quantities are
 * formatted (prefix + range + unit); textual quantities pass through
 * verbatim. No numeric quantity -> '' (never invented, never a fallback
 * phrase); the row then shows the name alone.
 */
function formatQuantity(ing: Ingredient): string {
  if (ing.scaled_quantity_text) return ing.scaled_quantity_text;
  const hasMin = ing.quantity_min !== undefined && ing.quantity_min !== null;
  const hasMax = ing.quantity_max !== undefined && ing.quantity_max !== null;
  const prefix = ing.prefix ? `${ing.prefix} ` : '';
  const unit = ing.unit ? ` ${ing.unit}` : '';
  if (hasMin && hasMax) {
    const range = ing.quantity_min === ing.quantity_max ? `${ing.quantity_min}` : `${ing.quantity_min}–${ing.quantity_max}`;
    return `${prefix}${range}${unit}`;
  }
  if (hasMin) return `${prefix}${ing.quantity_min}${unit}`;
  if (ing.original_text && ing.original_text !== ing.name) return ing.original_text;
  return '';
}

/** Sentence-case the first letter only; the rest of the name stays verbatim. */
function displayName(name: string): string {
  return name ? name.charAt(0).toUpperCase() + name.slice(1) : name;
}

function strList(data: unknown, ...keys: string[]): string[] {
  if (!data || typeof data !== 'object') return [];
  const rec = data as Record<string, unknown>;
  for (const key of keys) {
    const v = rec[key];
    if (Array.isArray(v)) return v.filter((x): x is string => typeof x === 'string');
  }
  return [];
}

/** Image with https normalization + consistent branded fallback on error/missing. */
function RecipeImage({ src, name, className }: { src?: string; name: string; className: string }) {
  const [failed, setFailed] = useState(false);
  const url = src?.startsWith('http://') ? `https://${src.slice(7)}` : src;
  if (!url || failed) {
    return (
      <div className={`rv-img-placeholder ${className}`} aria-hidden="true">
        <Icon name="bookOpen" size={32} />
      </div>
    );
  }
  return <img src={url} alt={name} className={className} loading="lazy" referrerPolicy="no-referrer" onError={() => setFailed(true)} />;
}

// ---------- component ----------

type View = 'search' | 'detail' | 'compare';

interface RecipeViewerProps {
  initialTool?: string;
  initialArgs?: Record<string, unknown>;
  initialResult?: unknown;
}

export function RecipeViewer({ initialTool, initialArgs, initialResult }: RecipeViewerProps) {
  const { callTool, loading: toolLoading, lastError, isConnected } = useMcpTool();
  const [view, setView] = useState<View>('search');
  const [error, setError] = useState<string | null>(null);

  // Search state
  const [recipes, setRecipes] = useState<Recipe[]>([]);
  const [searchParams, setSearchParams] = useState<SearchParams>({ query: '' });
  const [filterExpanded, setFilterExpanded] = useState(false);
  const [loading, setLoading] = useState(false);
  const [filteredCount, setFilteredCount] = useState(0);
  const [countIsPartial, setCountIsPartial] = useState(false);
  const [searched, setSearched] = useState(false);
  const [categories, setCategories] = useState<string[]>([]);
  const [filterMeta, setFilterMeta] = useState<FilterMetadata>({});
  const [compareIds, setCompareIds] = useState<string[]>([]);

  // Detail state
  const [detail, setDetail] = useState<DetailResult | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [currentServings, setCurrentServings] = useState<number | string>(0);
  const [originalServings, setOriginalServings] = useState<number | string>(0);
  const [isScaled, setIsScaled] = useState(false);
  const [scaling, setScaling] = useState(false);

  // Compare state
  const [comparison, setComparison] = useState<ComparisonResult | null>(null);
  const [compareLoading, setCompareLoading] = useState(false);

  const fail = (msg: string) => setError(msg);

  // ---- tools (real MCP calls only) ----

  const performSearch = useCallback(
    async (params: SearchParams) => {
      if (!isConnected) return fail('Inte ansluten till MCP-värden');
      setLoading(true);
      setError(null);
      try {
        const clean: Record<string, unknown> = {};
        Object.entries(params).forEach(([key, value]) => {
          if (value === undefined || value === '' || value === null) return;
          if (Array.isArray(value) && value.length === 0) return;
          if ((key === 'must' || key === 'should' || key === 'must_not') && typeof value === 'string') {
            const parsed = parseCondInput(value);
            if (parsed?.length) clean[key] = parsed;
            return;
          }
          clean[key] = value;
        });
        const result: McpToolResult<SearchResultData> = await callTool<SearchResultData>('search_recipes', clean);
        if (result.isError || !result.data) {
          fail(result.error || 'Sökningen misslyckades');
          setRecipes([]);
        } else if ((result.data as unknown as { error?: string }).error) {
          fail((result.data as unknown as { error: string }).error);
          setRecipes([]);
        } else {
          setRecipes(resultRecipes(result.data));
          setFilteredCount(result.data.filtered_count ?? result.data.total ?? 0);
          setCountIsPartial(Boolean(result.data.count_is_partial));
          if (result.data.categories?.length) setCategories(result.data.categories);
        }
      } catch (err) {
        fail(err instanceof Error ? err.message : 'Sökningen misslyckades');
        setRecipes([]);
      } finally {
        setLoading(false);
        setSearched(true);
      }
    },
    [callTool, isConnected],
  );

  const openRecipe = useCallback(
    async (key: Recipe | string) => {
      if (!isConnected) return fail('Inte ansluten till MCP-värden');
      const id = typeof key === 'string' ? key : recipeKey(key);
      setView('detail');
      setDetailLoading(true);
      setError(null);
      setDetail(null);
      try {
        const result: McpToolResult<DetailResult> = await callTool<DetailResult>('get_recipe', { recipe_id: id });
        if (result.isError || !result.data) return fail(result.error || 'Kunde inte hämta receptet');
        if ((result.data as unknown as { error?: string }).error) return fail((result.data as unknown as { error: string }).error);
        setDetail(result.data);
        const sv = result.data.servings;
        setCurrentServings(sv ?? 0);
        setOriginalServings(sv ?? 0);
        setIsScaled(Boolean(result.data.scaled_ingredient_groups) || result.data.target_servings !== undefined);
      } catch (err) {
        fail(err instanceof Error ? err.message : 'Kunde inte hämta receptet');
      } finally {
        setDetailLoading(false);
      }
    },
    [callTool, isConnected],
  );

  const handleScale = useCallback(
    async (servings: number) => {
      if (!detail || scaling || servings < 1 || servings > 50) return;
      const scaleId = recipeKey(detail);
      setScaling(true);
      setError(null);
      try {
        const result: McpToolResult<DetailResult> = await callTool<DetailResult>('scale_recipe', {
          recipe_id: scaleId,
          servings,
        });
        if (result.isError || !result.data) {
          fail(result.error || 'Kunde inte skala receptet');
          setCurrentServings(originalServings);
          return;
        }
        if ((result.data as unknown as { error?: string }).error) {
          fail((result.data as unknown as { error: string }).error);
          setCurrentServings(originalServings);
          return;
        }
        // Merge: scale result only carries servings/groups; keep detail fields.
        setDetail((prev) => (prev ? { ...prev, ...result.data } : result.data));
        setCurrentServings(result.data.target_servings ?? servings);
        if (result.data.original_servings) setOriginalServings(result.data.original_servings);
        setIsScaled(true);
      } catch (err) {
        fail(err instanceof Error ? err.message : 'Kunde inte skala receptet');
        setCurrentServings(originalServings);
      } finally {
        setScaling(false);
      }
    },
    [callTool, detail, originalServings, scaling],
  );

  const runCompare = useCallback(
    async (ids: string[]) => {
      if (!isConnected) return fail('Inte ansluten till MCP-värden');
      if (ids.length < 2) return fail('Välj minst 2 recept för att jämföra');
      if (ids.length > 5) return fail('Maximalt 5 recept kan jämföras samtidigt');
      setView('compare');
      setCompareLoading(true);
      setError(null);
      try {
        const result: McpToolResult<ComparisonResult> = await callTool<ComparisonResult>('compare_recipes', {
          recipe_ids: ids,
        });
        if (result.isError || !result.data) return fail(result.error || 'Jämförelsen misslyckades');
        if ((result.data as unknown as { error?: string }).error)
          return fail((result.data as unknown as { error: string }).error);
        setComparison(result.data);
      } catch (err) {
        fail(err instanceof Error ? err.message : 'Jämförelsen misslyckades');
      } finally {
        setCompareLoading(false);
      }
    },
    [callTool, isConnected],
  );

  const toggleCompare = useCallback(
    (key: string) => {
      setCompareIds((prev) => {
        if (prev.includes(key)) return prev.filter((k) => k !== key);
        if (prev.length >= 5) {
          fail('Maximalt 5 recept kan jämföras samtidigt');
          return prev;
        }
        return [...prev, key];
      });
    },
    [],
  );

  // Filter values come from the server (get_recipe_filters / get_recipe_categories),
  // never hardcoded in the frontend; meal/difficulty selects keep the same
  // server-returned values, falling back to nothing invented if unavailable.
  useEffect(() => {
    if (!isConnected) return;
    let cancelled = false;
    (async () => {
      const [meta, cats] = await Promise.all([
        callTool<FilterMetadata>('get_recipe_filters', {}),
        callTool<{ categories?: string[] }>('get_recipe_categories', {}),
      ]);
      if (cancelled) return;
      if (!meta.isError && meta.data) setFilterMeta(meta.data);
      const catList = cats.data?.categories ?? [];
      if (catList.length) setCategories(catList);
    })();
    return () => {
      cancelled = true;
    };
  }, [callTool, isConnected]);

  // Initial tool invocation from the host (search / get_recipe / scale / compare).
  const initialHandled = useCallback(() => {
    if (!initialResult && !initialTool) return;
    const data = initialResult as (SearchResultData & DetailResult & ComparisonResult) | undefined;
    const toolError = data && typeof data === 'object' ? (data as { error?: string }).error : undefined;
    if (toolError) {
      setError(toolError);
      return;
    }
    switch (initialTool) {
      case 'compare_recipes': {
        const cmp = data as ComparisonResult | undefined;
        if (cmp?.recipes?.length) {
          setComparison(cmp);
          setCompareIds(cmp.recipes.map(recipeKey));
          setView('compare');
        } else if (Array.isArray(initialArgs?.recipe_ids)) {
          void runCompare((initialArgs.recipe_ids as (string | number)[]).map(String));
        }
        break;
      }
      case 'get_recipe':
      case 'scale_recipe': {
        const det = data as DetailResult | undefined;
        if (det && (det.name || det.ingredients?.length || det.scaled_ingredient_groups?.length)) {
          setDetail(det);
          const sv = det.target_servings ?? det.servings ?? 0;
          setCurrentServings(sv);
          setOriginalServings(det.original_servings ?? det.servings ?? 0);
          setIsScaled(Boolean(det.scaled_ingredient_groups) || det.target_servings !== undefined);
          setView('detail');
        } else if (initialArgs?.recipe_id !== undefined) {
          void openRecipe(String(initialArgs.recipe_id));
        }
        break;
      }
      default: {
        const search = data as SearchResultData | undefined;
        if (search && (search.recipes?.length || search.items?.length || search.total !== undefined)) {
          setRecipes(resultRecipes(search));
          setFilteredCount(search.filtered_count ?? search.total ?? 0);
          setCountIsPartial(Boolean(search.count_is_partial));
          if (search.categories?.length) setCategories(search.categories);
          setSearched(true);
        }
        if (initialArgs) setSearchParams(initialArgs as SearchParams);
        setView('search');
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialTool, initialArgs, initialResult]);

  useEffect(() => {
    initialHandled();
  }, [initialHandled]);

  const paramChange = (key: string, value: unknown) =>
    setSearchParams((prev) => ({ ...prev, [key]: value }));

  // Discrete filter/sort controls apply immediately: build the next params
  // from current state (React state is async) and search with them.
  const applyParam = (key: keyof SearchParams, value: SearchParams[keyof SearchParams]) => {
    const next: SearchParams = { ...searchParams, [key]: value };
    setSearchParams(next);
    void performSearch(next);
  };

  // SDK Select onChange receives the selected Option object, not a string.
  const selectValue = (option: SelectOption | string): string =>
    typeof option === 'string' ? option : (option?.value ?? '');

  const hasActiveFilters = Object.entries(searchParams).some(
    ([key, value]) => key !== 'query' && present(value as never) && !(Array.isArray(value) && value.length === 0),
  );

  const clearFilters = () => {
    const next: SearchParams = { query: searchParams.query ?? '' };
    setSearchParams(next);
    void performSearch(next);
  };

  // ---------- sub-renders ----------

  const ratingBadge = (r: Recipe) => {
    const score = rated(r);
    if (score === undefined) return null;
    return (
      <Badge color="secondary" variant="soft" size="sm">
        <Icon name="star" size={12} className="mr-1" aria-hidden="true" />
        {score.toFixed(1)}
        {present(r.number_of_votes) ? ` (${r.number_of_votes} röster)` : ''}
      </Badge>
    );
  };

  const nutritionCards = (r: Recipe) => {
    const n = r.nutrition ?? {};
    const entries: Array<[string, number | undefined]> = [
      ['Protein', n.protein_gram],
      ['Kolhydrater', n.carb_gram],
      ['Fett', n.fat_gram],
      ['Energi', n.calories_per_serving ?? r.calories_per_serving],
    ];
    const any = entries.filter(([, v]) => present(v));
    const climate = climateOf(r);
    if (!any.length && climate === undefined) return null;
    return (
      <div className="recipe-detail-section">
        <h3 className="recipe-detail-section-title">Näringsvärde (per portion)</h3>
        {any.length > 0 && (
          <div className="nutrition-grid">
            {any.map(([label, value]) => (
              <div className="nutrition-item" key={label}>
                <div className="nutrition-value">
                  {value}
                  <span className="nutrition-unit">{label === 'Energi' ? ' kcal' : ' g'}</span>
                </div>
                <div className="nutrition-label">{label}</div>
              </div>
            ))}
          </div>
        )}
        {climate !== undefined && (
          <div style={{ marginTop: 8 }}>
            <ClimateIndicator kg={climate} />
          </div>
        )}
      </div>
    );
  };

  const ingredientRow = (ing: Ingredient, i: number) => {
    const quantity = formatQuantity(ing);
    const preparation =
      (present(ing.preparation) ? ing.preparation : undefined) ??
      (present(ing.original_text) && ing.original_text !== ing.name && ing.quantity_min == null
        ? ing.original_text
        : undefined);
    return (
      <li className="ingredient-item" key={`${ing.name}-${i}`}>
        {quantity && <div className="ingredient-quantity">{quantity}</div>}
        <div className="ingredient-info">
          <div className="ingredient-name">{displayName(ing.name)}</div>
          {preparation && <div className="ingredient-preparation">{preparation}</div>}
        </div>
      </li>
    );
  };

  const ingredientGroups = (groups: IngredientGroup[]) =>
    groups.map((g, idx) => (
      <div className="ingredient-group" key={idx}>
        {present(g.name) && <div className="ingredient-group-title">{g.name}</div>}
        <ul className="ingredient-list">{g.ingredients.map(ingredientRow)}</ul>
      </div>
    ));

  const renderSearch = () => {
    const mealOptions = filterMeta.meal_types?.length
      ? filterMeta.meal_types
      : strList(filterMeta, 'Måltid', 'meal_type');
    const difficultyOptions = filterMeta.difficulties?.length
      ? filterMeta.difficulties
      : strList(filterMeta, 'Svårighetsgrad', 'difficulty');
    const dietOptions = filterMeta.special_diets?.length
      ? filterMeta.special_diets
      : strList(filterMeta, 'Specialkost', 'special_diet');
    const categoryOptions = categories.length ? categories : (filterMeta.categories ?? []);

    if (loading) {
      return (
        <div className="widget-main rv-pad">
          <Text weight="semibold" size="xl" color="primary">Sök recept</Text>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 rv-mt">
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
        </div>
      );
    }

    return (
      <div className="widget-main rv-pad">
        <div className="rv-brand">
          <span className="rv-brand-name">Coop Recept</span>
          <span className="rv-brand-sub">Sök och jämför recept från Coop</span>
        </div>
        <Card className="mb-6">
          <CardContent className="p-4">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void performSearch(searchParams);
              }}
              className="space-y-4"
            >
              <Flex gap="2" wrap="wrap">
                <Flex className="flex-1" style={{ minWidth: 'min(280px, 100%)' }} gap="2">
                  <label htmlFor="rv-search" className="sr-only">Sök recept</label>
                  <Input
                    id="rv-search"
                    type="search"
                    placeholder="Sök recept (t.ex. tacos, lax, vegetariskt)..."
                    value={searchParams.query ?? ''}
                    onChange={(e) => paramChange('query', e.target.value)}
                    onKeyDown={(e) => {
                      // CDS SearchField: Escape clears and keeps focus.
                      if (e.key === 'Escape' && (searchParams.query ?? '') !== '') {
                        e.preventDefault();
                        paramChange('query', '');
                      }
                    }}
                    className="flex-1 rv-search-input"
                    size="lg"
                    startAdornment={<Icons.Search width={20} height={20} aria-hidden="true" />}
                    aria-label="Sök recept"
                  />
                  {(searchParams.query ?? '') !== '' && (
                    <Button
                      type="button"
                      variant="ghost"
                      color="secondary"
                      size="sm"
                      aria-label="Rensa sökning"
                      onClick={(e) => {
                        paramChange('query', '');
                        document.getElementById('rv-search')?.focus();
                        void e;
                      }}
                    >
                      Rensa
                    </Button>
                  )}
                  <Button type="submit" size="lg" color="primary" disabled={loading}>
                    Sök
                  </Button>
                </Flex>
              </Flex>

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
                    <Button type="button" variant="ghost" size="sm" color="secondary" onClick={clearFilters}>
                      Rensa filter
                    </Button>
                  )}
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    color="secondary"
                    disabled={compareIds.length < 2}
                    onClick={() => void runCompare(compareIds)}
                  >
                    Jämför ({compareIds.length})
                  </Button>
                </Flex>

                {filterExpanded && (
                  <Flex gap="3" wrap="wrap" className="space-y-3">
                    <label className="rv-field">
                      <span>Kategori</span>
                      <Select
                        value={searchParams.category ?? ''}
                        onChange={(option: SelectOption) => applyParam('category', selectValue(option) || undefined)}
                        placeholder="Alla"
                        options={[{ value: '', label: 'Alla' }, ...categoryOptions.map((c) => ({ value: c, label: c }))]}
                      />
                    </label>
                    <label className="rv-field">
                      <span>Måltidstyp</span>
                      <Select
                        value={(searchParams.meal_type ?? [])[0] ?? ''}
                        onChange={(option: SelectOption) => { const v = selectValue(option); applyParam('meal_type', v ? [v] : undefined); }}
                        placeholder="Alla"
                        options={[{ value: '', label: 'Alla' }, ...mealOptions.map((c) => ({ value: c, label: c }))]}
                      />
                    </label>
                    <label className="rv-field">
                      <span>Svårighetsgrad</span>
                      <Select
                        value={searchParams.difficulty ?? ''}
                        onChange={(option: SelectOption) => applyParam('difficulty', selectValue(option) || undefined)}
                        placeholder="Alla"
                        options={[{ value: '', label: 'Alla' }, ...difficultyOptions.map((c) => ({ value: c, label: c }))]}
                      />
                    </label>
                    <label className="rv-field">
                      <span>Max tid (min)</span>
                      <Input
                        type="number"
                        placeholder="t.ex. 30"
                        value={searchParams.max_time_minutes ?? ''}
                        onChange={(e) => paramChange('max_time_minutes', e.target.value ? parseInt(e.target.value, 10) : undefined)}
                        onBlur={(e) => applyParam('max_time_minutes', e.target.value ? parseInt(e.target.value, 10) : undefined)}
                        size="sm"
                      />
                    </label>
                    <label className="rv-field">
                      <span>Min betyg</span>
                      <Select
                        value={searchParams.min_rating !== undefined ? String(searchParams.min_rating) : ''}
                        onChange={(option: SelectOption) => { const v = selectValue(option); applyParam('min_rating', v ? parseFloat(v) : undefined); }}
                        placeholder="Alla"
                        options={[
                          { value: '', label: 'Alla' },
                          { value: '4.5', label: '4.5+' },
                          { value: '4', label: '4+' },
                          { value: '3.5', label: '3.5+' },
                          { value: '3', label: '3+' },
                        ]}
                      />
                    </label>
                    <label className="rv-field">
                      <span>Kostpreferens</span>
                      <Select
                        value={searchParams.special_diet?.[0] ?? ''}
                        onChange={(option: SelectOption) => { const v = selectValue(option); applyParam('special_diet', v ? [v] : undefined); }}
                        placeholder="Alla"
                        options={[{ value: '', label: 'Alla' }, ...dietOptions.map((c) => ({ value: c, label: c }))]}
                      />
                    </label>
                    <label className="rv-field">
                      <span>Sortera</span>
                      <Select
                        value={searchParams.sort_by ?? ''}
                        onChange={(option: SelectOption) => applyParam('sort_by', selectValue(option) || undefined)}
                        placeholder="Relevans"
                        options={[
                          { value: '', label: 'Relevans' },
                          { value: 'rating', label: 'Bäst betyg' },
                          { value: 'cooking_time', label: 'Snabbast' },
                          { value: 'name', label: 'Namn A–Ö' },
                        ]}
                      />
                    </label>
                    <label className="rv-field">
                      <span>Måste innehålla (ALLA)</span>
                      <Input
                        type="text"
                        placeholder="t.ex. kyckling — eller ingredients: lax"
                        value={typeof searchParams.must === 'string' ? searchParams.must : (searchParams.must ?? []).map((c) => c.value).join(', ')}
                        onChange={(e) => paramChange('must', e.target.value || undefined)}
                        onBlur={(e) => applyParam('must', e.target.value || undefined)}
                        size="sm"
                      />
                    </label>
                    <label className="rv-field">
                      <span>Minst en av (OR)</span>
                      <Input
                        type="text"
                        placeholder="t.ex. lax, torsk"
                        value={typeof searchParams.should === 'string' ? searchParams.should : (searchParams.should ?? []).map((c) => c.value).join(', ')}
                        onChange={(e) => paramChange('should', e.target.value || undefined)}
                        onBlur={(e) => applyParam('should', e.target.value || undefined)}
                        size="sm"
                      />
                    </label>
                    <label className="rv-field">
                      <span>Utan (aldrig)</span>
                      <Input
                        type="text"
                        placeholder="t.ex. ingredients: svamp"
                        value={typeof searchParams.must_not === 'string' ? searchParams.must_not : (searchParams.must_not ?? []).map((c) => (c.field ? `${c.field}: ${c.value}` : c.value)).join(', ')}
                        onChange={(e) => paramChange('must_not', e.target.value || undefined)}
                        onBlur={(e) => applyParam('must_not', e.target.value || undefined)}
                        size="sm"
                      />
                    </label>
                    <p className="rv-hint-xs">
                      Semantik: Måste=ALLA, Minst en=OR, Utan=aldrig. Specialkost är en etikett — kontrollera alltid hela
                      ingredienslistan vid allergi. Filter (utom sökord/kategori) gäller bara den hämtade sidan från Coop.
                    </p>
                  </Flex>
                )}
              </div>
            </form>
          </CardContent>
        </Card>

        <div className="mb-4" aria-live="polite">
          <Text weight="medium" size="lg">
            {!searched
              ? 'Sök efter recept för att se resultat'
              : filteredCount > 0
                ? countIsPartial
                  ? `Visar ${recipes.length} av ${filteredCount} träffar i hämtad sida (katalogen kan ha fler)`
                  : `Visar ${recipes.length} av ${filteredCount} recept`
                : 'Inga recept hittades'}
          </Text>
        </div>

        {recipes.length > 0 ? (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
            {recipes.map((recipe) => {
              const key = recipeKey(recipe);
              const img = recipeImage(recipe);
              const inCompare = compareIds.includes(key);
              return (
                <Card key={key} className="recipe-card h-full">
                  <div className="relative">
                    <RecipeImage src={img} name={recipe.name} className="rv-card-img" />
                    {rated(recipe) !== undefined && (
                      <div className="absolute bottom-2 right-2 rv-rating-chip">
                        <Icon name="star" size={12} />
                        {rated(recipe)!.toFixed(1)}
                      </div>
                    )}
                  </div>
                  <CardContent className="p-4 flex flex-col flex-1 gap-3">
                    <CardTitle className="text-base line-clamp-2">{recipe.name}</CardTitle>
                    {present(recipe.description) && (
                      <CardDescription className="text-sm line-clamp-3 flex-1">{recipe.description}</CardDescription>
                    )}
                    <Flex gap="2" wrap="wrap">
                      {present(cookTimeOf(recipe)) && (
                        <Badge variant="soft" color="secondary" size="sm">
                          <Icon name="clock" size={12} className="mr-1" aria-hidden="true" />
                          {formatTime(cookTimeOf(recipe))}
                        </Badge>
                      )}
                      {present(recipe.difficulty) && (
                        <Badge variant="soft" color="secondary" size="sm">{recipe.difficulty}</Badge>
                      )}
                      {present(recipe.servings) && (
                        <Badge variant="soft" color="secondary" size="sm">
                          <Icon name="users" size={12} className="mr-1" aria-hidden="true" />
                          {recipe.servings} portioner
                        </Badge>
                      )}
                      {!img && ratingBadge(recipe)}
                    </Flex>
                    {present(recipe.categories) && recipe.categories.length > 0 && (
                      /* gap 8px (was 1px => tags ran together as one string);
                         key on the category value, not the array index. */
                      <Flex gap={2} wrap="wrap">
                        {recipe.categories.slice(0, 3).map((cat) => (
                          <Badge key={cat} variant="soft" color="secondary" size="sm">{cat}</Badge>
                        ))}
                        {recipe.categories.length > 3 && (
                          <Badge variant="soft" color="secondary" size="sm">+{recipe.categories.length - 3} fler</Badge>
                        )}
                      </Flex>
                    )}
                    <Flex gap="2" className="w-full mt-auto">
                      <Button color="primary" variant="solid" size="sm" className="flex-1" onClick={() => void openRecipe(recipe)}>
                        Visa recept
                      </Button>
                      <Button
                        color={inCompare ? 'primary' : 'secondary'}
                        variant={inCompare ? 'solid' : 'outline'}
                        size="sm"
                        onClick={() => toggleCompare(key)}
                        aria-pressed={inCompare}
                      >
                        {inCompare ? 'Vald' : 'Jämför'}
                      </Button>
                    </Flex>
                  </CardContent>
                </Card>
              );
            })}
          </div>
        ) : (
          searched && (
            <div className="text-center py-12">
              <Icon name="bookOpen" size={48} className="mx-auto mb-4 text-muted" />
              <Text size="lg" color="secondary" weight="medium">
                {searchParams.query ? 'Inga recept matchade din sökning' : 'Inga recept hittades'}
              </Text>
              <Text size="sm" color="muted" className="mt-2">
                Prova att förändra sökorden eller filter — eller bredda sökningen (filter gäller bara hämtad sida).
              </Text>
              {hasActiveFilters && (
                <div className="mt-4">
                  <Button type="button" color="primary" variant="solid" size="sm" onClick={clearFilters}>
                    Rensa filter
                  </Button>
                </div>
              )}
            </div>
          )
        )}
      </div>
    );
  };

  const renderDetail = () => {
    if (detailLoading) {
      return (
        <div className="widget-main rv-pad">
          <div className="space-y-4">
            <Skeleton className="h-8 w-1/3" />
            <Skeleton className="h-40 w-full rounded-lg" />
            <SkeletonText className="h-4 w-full" />
            <Separator />
            {Array.from({ length: 5 }).map((_, i) => (
              <SkeletonText key={i} className="h-5 w-full" />
            ))}
          </div>
        </div>
      );
    }

    const back = (
      <Button color="secondary" variant="ghost" size="sm" onClick={() => setView('search')} className="mb-3">
        ← Tillbaka till sökresultat
      </Button>
    );

    if (!detail) {
      return (
        <div className="widget-main rv-pad">
          {back}
          <div className="text-center py-12">
            <Icon name="bookOpen" size={48} className="mx-auto mb-4 text-muted" />
            <Text size="lg" color="secondary" weight="medium">Kunde inte ladda receptet</Text>
          </div>
        </div>
      );
    }

    const img = recipeImage(detail);
    const groups: IngredientGroup[] =
      detail.scaled_ingredient_groups?.length
        ? detail.scaled_ingredient_groups
        : detail.ingredient_groups?.length
          ? detail.ingredient_groups
          : detail.ingredients?.length
            ? [{ name: '', ingredients: detail.scaled_ingredients?.length ? detail.scaled_ingredients : detail.ingredients }]
            : [];
    const servingsNum = Number(currentServings);

    return (
      <div className="widget-main rv-pad">
        {back}
        <div className="space-y-6 max-w-3xl mx-auto">
          <RecipeImage src={img} name={detail.name} className="rv-hero-img" />

          <div>
            <Text weight="semibold" size="2xl" className="mb-2">{detail.name}</Text>
            {present(detail.description) && <Text color="secondary" className="mb-4">{detail.description}</Text>}
            <Flex gap="2" wrap="wrap">
              {present(detail.url) && (
                <Button color="secondary" variant="ghost" size="sm" onClick={() => window.open(detail.url, '_blank', 'noopener')}>
                  <Icon name="externalLink" size={14} className="mr-1" />
                  Visa på Coop.se
                </Button>
              )}
              {present(detail.difficulty) && (
                <Badge color="secondary" variant="soft" size="md">{detail.difficulty}</Badge>
              )}
              {ratingBadge(detail)}
            </Flex>
          </div>

          <Flex gap="2" wrap="wrap">
            {present(detail.servings) && (
              <Badge color="secondary" variant="soft" size="md">
                <Icon name="users" size={12} className="mr-1" aria-hidden="true" />
                {isScaled && present(originalServings) && Number(originalServings) !== servingsNum
                  ? `${originalServings} → ${currentServings} portioner`
                  : `${detail.servings} portioner`}
              </Badge>
            )}
            {present(totalTimeOf(detail)) && (
              <Badge color="secondary" variant="soft" size="md">
                <Icon name="clock" size={12} className="mr-1" aria-hidden="true" />
                {formatTime(totalTimeOf(detail))}
              </Badge>
            )}
            {present(prepTimeOf(detail)) && (
              <Badge color="secondary" variant="soft" size="md">Förberedelse: {formatTime(prepTimeOf(detail))}</Badge>
            )}
            {present(cookTimeOf(detail)) && present(totalTimeOf(detail)) && cookTimeOf(detail) !== totalTimeOf(detail) && (
              <Badge color="secondary" variant="soft" size="md">Tillagning: {formatTime(cookTimeOf(detail))}</Badge>
            )}
            {present(detail.categories) &&
              detail.categories.map((cat) => (
                <Badge key={cat} color="secondary" variant="soft" size="sm">{cat}</Badge>
              ))}
          </Flex>

          {present(detail.servings) && (
            <Card>
              <CardContent className="p-4">
                <Flex align="center" justify="space-between" wrap="wrap" gap="3">
                  <Flex align="center" gap="3">
                    <Text weight="medium" color="secondary">Justera portioner:</Text>
                    <Flex align="center" gap="2">
                      <Button color="secondary" variant="outline" size="sm" onClick={() => void handleScale(Math.max(1, servingsNum - 1))} disabled={scaling || !present(servingsNum) || servingsNum <= 1} aria-label="Minska portioner">
                        <Icon name="chevronLeft" size={16} />
                      </Button>
                      <Input
                        type="number"
                        min="1"
                        max="50"
                        value={currentServings}
                        onChange={(e) => {
                          const val = parseInt(e.target.value, 10);
                          if (!Number.isNaN(val) && val >= 1 && val <= 50 && val !== servingsNum) void handleScale(val);
                        }}
                        className="w-20 text-center"
                        size="sm"
                        aria-label="Antal portioner"
                      />
                      <Button color="secondary" variant="outline" size="sm" onClick={() => void handleScale(Math.min(50, servingsNum + 1))} disabled={scaling || servingsNum >= 50} aria-label="Öka portioner">
                        <Icon name="chevronRight" size={16} />
                      </Button>
                    </Flex>
                  </Flex>
                  {isScaled && present(originalServings) && Number(originalServings) !== servingsNum && (
                    <Button color="secondary" variant="ghost" size="sm" onClick={() => void handleScale(Number(originalServings))}>
                      Återställ till original ({originalServings})
                    </Button>
                  )}
                </Flex>
                {scaling && (
                  <Flex align="center" gap="2" className="mt-2 text-sm color-secondary">
                    <Icon name="spin" size={14} className="animate-spin" />
                    Skalar recept...
                  </Flex>
                )}
              </CardContent>
            </Card>
          )}

          {nutritionCards(detail)}

          <div className="recipe-detail-section">
            <h3 className="recipe-detail-section-title">Ingredienser</h3>
            {groups.length ? (
              ingredientGroups(groups)
            ) : (
              <Text color="secondary" className="text-center py-8">Inga ingredienser tillgängliga</Text>
            )}
          </div>

          {detail.instructions && detail.instructions.length > 0 && (
            <div className="recipe-detail-section">
              <h3 className="recipe-detail-section-title">Instruktioner</h3>
              <ol className="instruction-list">
                {detail.instructions.map((step, idx) => (
                  <li className="instruction-item" key={idx}>
                    <div className="instruction-number">{idx + 1}</div>
                    <div className="instruction-content">{step}</div>
                  </li>
                ))}
              </ol>
            </div>
          )}
        </div>
      </div>
    );
  };

  const renderCompare = () => {
    if (compareLoading) {
      return (
        <div className="widget-main rv-pad">
          <div className="space-y-4">
            <Skeleton className="h-8 w-1/3" />
            <Skeleton className="h-40 w-full rounded-lg" />
            <SkeletonText className="h-4 w-full" />
            <Separator />
            {Array.from({ length: 5 }).map((_, i) => (
              <SkeletonText key={i} className="h-5 w-full" />
            ))}
          </div>
        </div>
      );
    }

    const back = (
      <Button color="secondary" variant="ghost" size="sm" onClick={() => setView('search')} className="mb-3">
        ← Tillbaka till sökresultat
      </Button>
    );

    if (!comparison || !comparison.recipes?.length) {
      return (
        <div className="widget-main rv-pad">
          {back}
          <div className="text-center py-12">
            <Icon name="bookOpen" size={48} className="mx-auto mb-4 text-muted" />
            <Text size="lg" color="secondary" weight="medium">Välj recept för att jämföra</Text>
            <Text size="sm" color="secondary" className="mt-2">
              Markera 2–5 recept med “Jämför” i sökvyn och tryck på Jämför.
            </Text>
          </div>
        </div>
      );
    }

    const recs = comparison.recipes;
    const row = (label: string, value: (r: Recipe) => React.ReactNode, showIf?: (r: Recipe) => boolean) => {
      const active = showIf ? recs.some((r) => present(value(r) as never) && showIf(r)) : recs.some((r) => present(value(r) as never));
      if (!active) return null;
      return (
        <TableRow key={label}>
          <TableCell><Text weight="medium" size="sm">{label}</Text></TableCell>
          {recs.map((r) => (
            <TableCell key={recipeKey(r)} className="text-center">
              {present(value(r) as never) ? value(r) : '—'}
            </TableCell>
          ))}
        </TableRow>
      );
    };

    // Raw backend `differences` are NOT rendered: the curated rows below cover
    // every compared field once, with Swedish labels and consistent formatting.
    // (Rendering raw snake_case/full-precision values duplicated every row.)
    const COMMON_LABELS: Record<string, string> = {
      servings: 'Portioner',
      cooking_time_minutes: 'Total tid',
      cook_time_minutes: 'Tillagning',
      cooking_time: 'Tillagning',
      prep_time_minutes: 'Förberedelse',
      prep_time: 'Förberedelse',
      difficulty: 'Svårighet',
      rating: 'Betyg',
      calories_per_serving: 'Energi (kcal/portion)',
      climate_impact_kg: 'Klimat (kg CO₂e/portion)',
      protein_gram: 'Protein (g/portion)',
      carb_gram: 'Kolhydrater (g/portion)',
      fat_gram: 'Fett (g/portion)',
      shared_ingredients: 'Gemensamma ingredienser',
      shared_categories: 'Gemensamma kategorier',
    };
    const formatCommonValue = (key: string, value: unknown): string => {
      if (Array.isArray(value)) return value.map(String).join(', ');
      if (key === 'rating' && typeof value === 'number') return value.toFixed(1);
      if (key === 'climate_impact_kg' && typeof value === 'number') return `${formatKg(value)} kg CO₂e`;
      if (key === 'calories_per_serving' && typeof value === 'number') return `${Math.round(value)} kcal`;
      if (
        (key === 'cooking_time_minutes' || key === 'cook_time_minutes' || key === 'prep_time_minutes') &&
        typeof value === 'number'
      )
        return formatTime(value);
      return String(value);
    };

    return (
      <div className="widget-main rv-pad">
        {back}
        <div className="mb-6">
          <Text weight="semibold" size="xl" color="primary">Jämför recept</Text>
        </div>
        <div
          className={
            recs.length <= 2
              ? 'grid gap-4 sm:grid-cols-2 mb-6'
              : recs.length === 3
                ? 'grid gap-4 sm:grid-cols-2 lg:grid-cols-3 mb-6'
                : 'grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 mb-6'
          }
        >
          {recs.map((r) => (
            <Card key={recipeKey(r)} className="comparison-card h-full">
              <RecipeImage src={recipeImage(r)} name={r.name} className="rv-compare-img" />
              <CardContent className="p-4">
                <CardTitle className="text-base line-clamp-2 mb-2">{r.name}</CardTitle>
                <Flex gap={2} wrap="wrap">
                  {present(totalTimeOf(r)) && <Badge variant="soft" color="secondary" size="sm">{formatTime(totalTimeOf(r))}</Badge>}
                  {ratingBadge(r)}
                  {present(r.difficulty) && <Badge variant="soft" color="secondary" size="sm">{r.difficulty}</Badge>}
                  {climateOf(r) !== undefined && (
                    <Badge variant="soft" color="secondary" size="sm">
                      <ClimateIndicator kg={climateOf(r)} />
                    </Badge>
                  )}
                </Flex>
                <Button color="primary" variant="solid" size="sm" className="w-full mt-3" onClick={() => void openRecipe(r)}>
                  Visa recept
                </Button>
              </CardContent>
            </Card>
          ))}
        </div>

        <Card className="mb-6">
          <CardContent>
              <Table className="comparison-table">
                <TableHeader>
                  <TableRow>
                    <TableHead>Egenskap</TableHead>
                    {recs.map((r) => (
                      <TableHead key={recipeKey(r)} className="text-center">
                        <Text weight="medium" size="sm">{r.name}</Text>
                      </TableHead>
                    ))}
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {row('Portioner', (r) => r.servings)}
                  {row('Total tid', (r) => totalTimeOf(r) !== undefined && totalTimeOf(r) !== null && totalTimeOf(r) !== '' ? formatTime(totalTimeOf(r)) : undefined)}
                  {row('Förberedelse', (r) => (present(prepTimeOf(r)) ? formatTime(prepTimeOf(r)) : undefined), (r) => present(prepTimeOf(r)))}
                  {row('Tillagning', (r) => (present(cookTimeOf(r)) ? formatTime(cookTimeOf(r)) : undefined), (r) => present(cookTimeOf(r)) && cookTimeOf(r) !== totalTimeOf(r))}
                  {row('Svårighet', (r) => r.difficulty)}
                  {row(
                    'Betyg',
                    (r) => (rated(r) !== undefined ? `${rated(r)!.toFixed(1)}${present(r.number_of_votes) ? ` (${r.number_of_votes})` : ''}` : undefined),
                    (r) => rated(r) !== undefined,
                  )}
                  {row(
                    'Kategorier',
                    (r) => (r.categories?.length ? r.categories.join(', ') : undefined),
                    (r) => Boolean(r.categories?.length),
                  )}
                  {row('Protein (g/portion)', (r) => r.nutrition?.protein_gram, (r) => present(r.nutrition?.protein_gram))}
                  {row('Kolhydrater (g/portion)', (r) => r.nutrition?.carb_gram, (r) => present(r.nutrition?.carb_gram))}
                  {row('Fett (g/portion)', (r) => r.nutrition?.fat_gram, (r) => present(r.nutrition?.fat_gram))}
                  {row('Energi (kcal/portion)', (r) => caloriesOf(r), (r) => present(caloriesOf(r)))}
                  {row(
                    'Klimat (kg CO₂e/portion)',
                    (r) => (climateOf(r) !== undefined ? formatKg(climateOf(r)!) : undefined),
                    (r) => climateOf(r) !== undefined,
                  )}
                  {row(
                    'Antal ingredienser',
                    (r) => r.ingredients_count ?? r.ingredients?.length,
                    (r) => present(r.ingredients_count ?? r.ingredients?.length),
                  )}
                </TableBody>
              </Table>
          </CardContent>
        </Card>

        {comparison.comparison?.common && Object.keys(comparison.comparison.common).length > 0 && (
          <Card>
            <CardHeader>
              <CardTitle>Gemensamma egenskaper</CardTitle>
            </CardHeader>
            <CardContent>
              <Flex gap="3" wrap="wrap">
                {Object.entries(comparison.comparison.common).map(([key, value]) => (
                  <Badge key={key} color="success" variant="soft" size="sm">
                    {COMMON_LABELS[key] ?? key}: {formatCommonValue(key, value)}
                  </Badge>
                ))}
              </Flex>
            </CardContent>
          </Card>
        )}
      </div>
    );
  };

  return (
    <div className="widget-container recipe-viewer">
      {(error || lastError) && (
        <div className="rv-pad rv-error-row">
          <Alert color="danger" title="Fel" description={error ?? lastError ?? ''} />
        </div>
      )}
      {!isConnected && !toolLoading ? (
        <div className="widget-main rv-pad text-center py-12">
          <Text size="lg" color="secondary" weight="medium">Ansluter till MCP-värden…</Text>
          <Text size="sm" color="muted" className="mt-2">
            Denna vy kräver en MCP-kompatibel värd (t.ex. ChatGPT med MCP Apps-stöd).
          </Text>
        </div>
      ) : view === 'detail' ? (
        renderDetail()
      ) : view === 'compare' ? (
        renderCompare()
      ) : (
        renderSearch()
      )}
    </div>
  );
}
