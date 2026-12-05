import { useCallback, useState } from 'react';
import { useApp } from '@modelcontextprotocol/ext-apps/react';
import type { CallToolResult } from '@modelcontextprotocol/client';

/**
 * Generic type for tool call results - handles both structuredContent and text content
 */
export interface McpToolResult<T = unknown> {
  data: T | null;
  error: string | null;
  isError: boolean;
  rawResult: CallToolResult | null;
}

/**
 * Normalizes a CallToolResult into a typed result with error handling
 */
export function normalizeToolResult<T>(result: CallToolResult): McpToolResult<T> {
  if (result.isError) {
    // Extract error message from content
    const errorText = result.content
      .filter((c): c is { type: 'text'; text: string } => c.type === 'text')
      .map((c) => c.text)
      .join('\n');
    return {
      data: null,
      error: errorText || 'Tool execution failed',
      isError: true,
      rawResult: result,
    };
  }

  // Try to extract structuredContent first
  if (result.structuredContent !== undefined) {
    return {
      data: result.structuredContent as T,
      error: null,
      isError: false,
      rawResult: result,
    };
  }

  // Fall back to text content
  const textContent = result.content
    .filter((c): c is { type: 'text'; text: string } => c.type === 'text')
    .map((c) => c.text)
    .join('\n');

  try {
    // Try to parse as JSON
    const parsed = JSON.parse(textContent);
    return {
      data: parsed as T,
      error: null,
      isError: false,
      rawResult: result,
    };
  } catch {
    // Return raw text if not JSON
    return {
      data: textContent as unknown as T,
      error: null,
      isError: false,
      rawResult: result,
    };
  }
}

/**
 * Hook for calling MCP server tools from the UI
 * Uses the app.callServerTool() method from @modelcontextprotocol/ext-apps
 */
export function useMcpTool() {
  const { app, isConnected } = useApp({
    appInfo: { name: 'Coop Recipes', version: '1.0.0' },
    capabilities: {
      tools: {
        listChanged: true,
      },
    },
    autoResize: true,
    strict: false,
  });
  const [loading, setLoading] = useState(false);
  const [lastError, setLastError] = useState<string | null>(null);

  const callTool = useCallback(
    async <T,>(toolName: string, args: Record<string, unknown>): Promise<McpToolResult<T>> => {
      if (!app) {
        return {
          data: null,
          error: 'MCP app not initialized',
          isError: true,
          rawResult: null,
        };
      }

      if (!isConnected) {
        return {
          data: null,
          error: 'Not connected to MCP host',
          isError: true,
          rawResult: null,
        };
      }

      setLoading(true);
      setLastError(null);

      try {
        const result = await app.callServerTool({
          name: toolName,
          arguments: args,
        });

        const normalized = normalizeToolResult<T>(result);

        if (normalized.isError) {
          setLastError(normalized.error);
        }

        return normalized;
      } catch (err) {
        const errorMsg = err instanceof Error ? err.message : 'Unknown error';
        setLastError(errorMsg);
        return {
          data: null,
          error: errorMsg,
          isError: true,
          rawResult: null,
        };
      } finally {
        setLoading(false);
      }
    },
    [app, isConnected]
  );

  return {
    callTool,
    loading,
    lastError,
    isConnected,
    app,
  };
}