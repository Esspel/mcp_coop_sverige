import { createRoot } from 'react-dom/client';
import App from './mcp-app';

// Import the design system CSS
import './coop-theme.css';

/**
 * Main entry point for the Coop MCP Apps UI.
 * Uses @modelcontextprotocol/ext-apps for official MCP App integration.
 */

const container = document.getElementById('root');
if (container) {
  const root = createRoot(container);
  root.render(<App />);
}

// Export for testing
export { App };