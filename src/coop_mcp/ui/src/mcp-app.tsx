import { useState } from 'react';
import { createRoot } from 'react-dom/client';
import { useApp } from '@modelcontextprotocol/ext-apps/react';
import { RecipeViewer } from './widgets/RecipeViewer';
import '@openai/apps-sdk-ui/css';
import './coop-theme.css';

/**
 * MCP App entry point (ui://coop/recipe-viewer) using
 * @modelcontextprotocol/ext-apps. One unified viewer replaces the old
 * search/detail/compare widgets:
 * - search_recipes           -> search view
 * - get_recipe / scale_recipe -> detail view
 * - compare_recipes          -> comparison view
 * The viewer navigates internally and calls tools via callServerTool.
 */

export default function App() {
  const [toolName, setToolName] = useState<string | undefined>(undefined);
  const [toolArgs, setToolArgs] = useState<Record<string, unknown> | undefined>(undefined);
  const [toolResult, setToolResult] = useState<unknown>(undefined);
  const [toolError, setToolError] = useState<string | undefined>(undefined);

  const { isConnected } = useApp({
    appInfo: { name: 'Coop Recipes', version: '1.0.0' },
    capabilities: {
      tools: {
        listChanged: true,
      },
    },
    autoResize: true,
    strict: false,
    onAppCreated: (appInstance) => {
      // Register handlers BEFORE connect()
      appInstance.ontoolinput = (params) => {
        setToolArgs((params?.arguments ?? {}) as Record<string, unknown>);
      };

      appInstance.ontoolresult = (result) => {
        if (!result) return;
        if (result.isError) {
          const text = (result.content ?? [])
            .filter((c): c is { type: 'text'; text: string } => c.type === 'text')
            .map((c) => c.text)
            .join('\n');
          setToolError(text || 'Verktygsanropet misslyckades');
          setToolResult(undefined);
          return;
        }
        setToolError(undefined);
        if (result.structuredContent !== undefined) {
          setToolResult(result.structuredContent);
        } else {
          const text = (result.content ?? [])
            .filter((c): c is { type: 'text'; text: string } => c.type === 'text')
            .map((c) => c.text)
            .join('\n');
          try {
            setToolResult(text ? JSON.parse(text) : undefined);
          } catch {
            setToolResult(undefined);
          }
        }
      };

      appInstance.onhostcontextchanged = (context) => {
        const name = context?.toolInfo?.tool?.name;
        if (name) setToolName(name);
        // Host theme is authoritative. SDK keys off [data-theme="dark"];
        // CDS ID26 (cds-code Tokens.md) keys off <html> classes:
        //   ID26 light -> `theme-id26-light`
        //   ID26 dark  -> `theme-dark theme-id26-dark`
        // Set all three so the viewer follows the host in iframes and a
        // future @coop/cds-tokens swap needs no app change.
        const theme = (context as { theme?: string } | undefined)?.theme;
        if (theme === 'dark' || theme === 'light') {
          document.documentElement.dataset.theme = theme;
          const cls = document.documentElement.classList;
          cls.toggle('theme-dark', theme === 'dark');
          cls.toggle('theme-id26-light', theme === 'light');
          cls.toggle('theme-id26-dark', theme === 'dark');
        }
      };
    },
  });

  return (
    <RecipeViewer
      initialTool={toolName}
      initialArgs={toolArgs}
      initialResult={toolError ? { error: toolError } : toolResult}
    />
  );
}

// Mount (index.html loads this module directly; without this the bundle
// tree-shakes away — the previous widgets had the same missing bootstrap).
const rootEl = document.getElementById('root');
if (rootEl) {
  createRoot(rootEl).render(<App />);
}
