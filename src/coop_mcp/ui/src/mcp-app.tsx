import { useState } from 'react';
import { useApp } from '@modelcontextprotocol/ext-apps/react';
import { SearchResultsWidget } from './widgets/SearchResultsWidget';
import { RecipeDetailWidget } from './widgets/RecipeDetailWidget';
import { RecipeComparisonWidget } from './widgets/RecipeComparisonWidget';

/**
 * MCP App entry point using @modelcontextprotocol/ext-apps
 *
 * This replaces the old skybridge-based approach. The App connects via
 * PostMessageTransport and receives tool input/result notifications from the host.
 *
 * Each widget type corresponds to a different tool:
 * - search_recipes → SearchResultsWidget
 * - get_recipe / scale_recipe → RecipeDetailWidget
 * - compare_recipes → RecipeComparisonWidget
 */

interface ToolArguments {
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
  recipe_id?: number | string;
  recipe_ids?: (number | string)[];
  urls?: string[];
  servings?: number;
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
}

interface SearchResultData {
  items?: Array<{
    id: number | string;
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
  }>;
  recipes?: Array<{
    id: number | string;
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
  }>;
  total: number;
  returned?: number;
  categories?: string[];
  facets?: unknown;
  filter_metadata?: Record<string, unknown>;
}

interface ToolResult {
  items?: Array<{
    id: number | string;
    name: string;
    description?: string;
    url?: string;
    image?: string;
    rating?: number;
    cooking_time?: number;
    servings?: number;
    categories?: string[];
  }>;
  total?: number;
  // Recipe detail fields
  id?: number | string;
  name?: string;
  description?: string;
  image?: string;
  ingredients?: any[];
  ingredient_groups?: Array<{ name: string; ingredients: any[] }>;
  instructions?: string[];
  nutrition?: {
    protein_gram?: number;
    carb_gram?: number;
    fat_gram?: number;
  };
  servings?: number;
  categories?: string[];
  cook_time?: number;
  prep_time?: number;
  total_time?: number;
  oven_temp?: number;
  rating?: number;
  scaled_ingredient_groups?: Array<{
    name: string;
    ingredients: Array<{
      name: string;
      quantity_min?: number;
      quantity_max?: number;
      unit?: string;
      prefix?: string;
      scaled_quantity_text?: string;
    }>;
  }>;
  target_servings?: number;
  // Comparison fields
  recipes?: Array<{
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
  }>;
  comparison?: {
    common: Record<string, any>;
    differences: Record<string, Record<string, any>>;
  };
}

type WidgetType = 'search-results' | 'recipe-detail' | 'recipe-comparison';

export default function App() {
  const [toolArgs, setToolArgs] = useState<ToolArguments>({});
  const [toolResult, setToolResult] = useState<ToolResult | null>(null);
  const [widgetType, setWidgetType] = useState<WidgetType>('search-results');

  const { isConnected, error: connectionError } = useApp({
    appInfo: { name: 'Coop Recipes', version: '1.0.0' },
    capabilities: {
      // Declare which tools this app can visualize
      tools: {
        listChanged: true,
      },
    },
    autoResize: true,
    strict: false,
    onAppCreated: (appInstance) => {
      // Register handlers BEFORE connect()
      // ontoolinput receives McpUiToolInputNotification["params"] = { arguments?: Record<string, unknown> }
      appInstance.ontoolinput = (params) => {
        const args = (params?.arguments ?? {}) as ToolArguments;
        setToolArgs(args);
      };

      // ontoolresult receives McpUiToolResultNotification["params"] = CallToolResult
      appInstance.ontoolresult = (result) => {
        // The result is a CallToolResult, we need to parse it
        if (result && !result.isError && result.structuredContent) {
          setToolResult(result.structuredContent as ToolResult);
        }
      };

      // onhostcontextchanged receives McpUiHostContext which contains toolInfo
      appInstance.onhostcontextchanged = (context) => {
        if (context?.toolInfo?.tool?.name) {
          const toolName = context.toolInfo.tool.name;
          switch (toolName) {
            case 'search_recipes':
              setWidgetType('search-results');
              break;
            case 'get_recipe':
            case 'scale_recipe':
              setWidgetType('recipe-detail');
              break;
            case 'compare_recipes':
              setWidgetType('recipe-comparison');
              break;
            default:
              setWidgetType('search-results');
          }
        }
      };
    },
  });

  // Handle case where app is not connected
  if (!isConnected || connectionError) {
    return (
      <div className="widget-container">
        <div className="widget-main p-4 text-center py-12">
          <div className="max-w-md mx-auto">
            <svg
              className="mx-auto h-12 w-12 text-muted"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={1.5}
                d="M18.364 5.636l-3.536 3.536m0 5.656l3.536 3.536M9.172 9.172L5.636 5.636m3.536 9.192l-3.536 3.536M21 12a9 9 0 11-18 0 9 9 0 0118 0zm-5 0a4 4 0 11-8 0 4 4 0 018 0z"
              />
            </svg>
            <h2 className="mt-4 text-lg font-medium color-text-primary">
              Ansluter till ChatGPT...
            </h2>
            <p className="mt-2 text-sm color-text-secondary">
              Denna app kräver en MCP-kompatibel värd (t.ex. ChatGPT med MCP Apps stöd).
            </p>
          </div>
        </div>
      </div>
    );
  }

  // Render the appropriate widget
  switch (widgetType) {
    case 'search-results':
      return <SearchResultsWidget initialArgs={toolArgs as SearchParams} initialResult={toolResult as SearchResultData | undefined} />;
    case 'recipe-detail':
      return <RecipeDetailWidget initialArgs={toolArgs as { recipe_id?: number | string; servings?: number }} initialResult={toolResult as any} />;
    case 'recipe-comparison':
      return <RecipeComparisonWidget initialArgs={toolArgs as { recipe_ids?: (number | string)[]; urls?: string[] }} initialResult={toolResult as any} />;
    default:
      return <div className="widget-container"><div className="widget-main p-4">Okänd widget typ: {widgetType}</div></div>;
  }
}