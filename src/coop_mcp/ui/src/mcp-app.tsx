import { useState, useCallback, useEffect } from 'react';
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
  recipe_id?: number | string;
  recipe_ids?: (number | string)[];
  urls?: string[];
  servings?: number;
}

interface ToolResult {
  items?: Array<{
    id: number | string;
    name: string;
    description?: string;
    url?: string;
    image?: string;
  }>;
  total?: number;
  categories?: string[];
  // Recipe detail fields
  id?: number | string;
  name?: string;
  description?: string;
  image?: string;
  ingredients?: any[];
  instructions?: string[];
  servings?: number;
  categories?: string[];
  rating?: number;
  prepTime?: number;
  cookTime?: number;
  // Comparison fields
  recipes?: any[];
}

type WidgetType = 'search-results' | 'recipe-detail' | 'recipe-comparison';

function App() {
  // Derive widget type from the tool name that invoked this app
  const [widgetType, setWidgetType] = useState<WidgetType | null>(null);
  const [toolArgs, setToolArgs] = useState<ToolArguments>({});
  const [toolResult, setToolResult] = useState<ToolResult | null>(null);
  const [hostContext, setHostContext] = useState<any>(null);

  const { app, isConnected, error } = useApp({
    appInfo: { name: 'Coop Recipes', version: '1.0.0' },
    capabilities: {
      // Declare which tools this app can visualize
      tools: ['search_recipes', 'get_recipe', 'scale_recipe', 'compare_recipes'],
    },
    autoResize: true,
    strict: false,
    onAppCreated: (appInstance) => {
      // Register handlers BEFORE connect()
      appInstance.ontoolinput = (notification) => {
        const args = (notification.params?.arguments ?? {}) as ToolArguments;
        const toolName = notification.method?.replace('ui/notifications/tool-input', '') || '';

        // Determine which widget to show based on the tool name
        // The host sends the tool name via the notification's toolInfo in hostContext
        setToolArgs(args);
      };

      appInstance.ontoolresult = (notification) => {
        const result = notification.params?.result as ToolResult;
        if (result) {
          setToolResult(result);
        }
      };

      appInstance.onhostcontextchanged = (notification) => {
        setHostContext(notification.params);
        // The tool that triggered this app is in notification.params.toolInfo
        if (notification.params.toolInfo?.tool?.name) {
          const toolName = notification.params.toolInfo.tool.name;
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
          }
        }
      };

      appInstance.onteardown = async () => {
        // Cleanup if needed
        return {};
      };
    },
  });

  // For debugging - log connection state
  useEffect(() => {
    if (error) {
      console.error('[MCP App] Connection error:', error);
    }
    console.log('[MCP App] Connection state:', isConnected ? 'connected' : 'connecting');
  }, [isConnected, error]);

  if (error) {
    return (
      <div style={{ padding: '16px', color: 'red' }}>
        Error: {error.message}
      </div>
    );
  }

  if (!isConnected || !widgetType) {
    return (
      <div style={{ padding: '16px', textAlign: 'center', color: '#666' }}>
        Connecting to host...
      </div>
    );
  }

  // Render the appropriate widget
  switch (widgetType) {
    case 'search-results':
      return <SearchResultsWidget initialArgs={toolArgs} initialResult={toolResult} />;
    case 'recipe-detail':
      return <RecipeDetailWidget initialArgs={toolArgs} initialResult={toolResult} />;
    case 'recipe-comparison':
      return <RecipeComparisonWidget initialArgs={toolArgs} initialResult={toolResult} />;
    default:
      return <div>Unknown widget type: {widgetType}</div>;
  }
}

export default App;