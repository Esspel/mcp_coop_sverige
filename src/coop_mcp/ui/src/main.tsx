import { createRoot } from 'react-dom/client';
import { AppsSDKUIProvider } from '@openai/apps-sdk-ui/components/AppsSDKUIProvider';
import { SearchResultsWidget } from './widgets/SearchResultsWidget';
import { RecipeDetailWidget } from './widgets/RecipeDetailWidget';
import { RecipeComparisonWidget } from './widgets/RecipeComparisonWidget';

// Import the design system CSS
import '@openai/apps-sdk-ui/css';
import './coop-theme.css';

/**
 * Main entry point for the Coop MCP Apps UI.
 * Uses @openai/apps-sdk-ui for official ChatGPT App integration.
 */

// Get widget type from URL or data attribute
const widgetType = new URLSearchParams(window.location.search).get('widget') || 'search-results';

// Widget components map
const widgets: Record<string, React.ComponentType<any>> = {
  'search-results': SearchResultsWidget,
  'recipe-detail': RecipeDetailWidget,
  'recipe-comparison': RecipeComparisonWidget,
};

const Widget = widgets[widgetType] || SearchResultsWidget;

const container = document.getElementById('root');
if (container) {
  const root = createRoot(container);
  root.render(
    <AppsSDKUIProvider linkComponent="a">
      <Widget />
    </AppsSDKUIProvider>
  );
}

// Handle skybridge protocol for MCP Apps
declare global {
  interface Window {
    skybridge?: {
      initialize: () => Promise<void>;
      send: (message: any) => void;
      onMessage: (handler: (message: any) => void) => void;
    };
  }
}

// Initialize skybridge if available (official MCP Apps protocol)
if (window.skybridge) {
  window.skybridge.initialize().then(() => {
    console.log('Skybridge initialized');
  }).catch((err) => {
    console.warn('Skybridge initialization failed:', err);
  });
}