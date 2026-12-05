/**
 * MCP Apps Bridge - JSON-RPC over postMessage
 *
 * Implements the MCP Apps bridge protocol for communication
 * between the widget and the host (ChatGPT or other MCP host).
 */

const MCP_APPS_MIME_TYPE = "text/html+skybridge";

class Bridge {
  constructor() {
    this.initialized = false;
    this._requestId = 0;
    this._pendingRequests = new Map();
    this._handlers = new Map();

    // Listen for messages from host
    window.addEventListener("message", this._handleMessage.bind(this));
  }

  /**
   * Initialize the bridge with the host.
   * Sends ui/initialize and waits for host confirmation.
   */
  async initialize() {
    if (this.initialized) {
      return;
    }

    const initResponse = await this._request("ui/initialize", {
      protocolVersion: "1.0",
      capabilities: {
        tools: true,
        state: true,
      },
    });

    this.initialized = true;

    // Notify host that we're ready
    this._notify("ui/notifications/initialized", {});

    return initResponse;
  }

  /**
   * Call a tool on the host.
   * The host forwards the tool call and returns the result.
   */
  async callTool(name, args = {}) {
    return await this._request("tools/call", {
      name,
      arguments: args,
    });
  }

  /**
   * Update the model context with user selections from the widget.
   * Use this when user selections in the UI need to be visible to the model.
   */
  async updateModelContext(context) {
    return await this._request("ui/update-model-context", {
      context,
    });
  }

  /**
   * Get the current widget state from the host.
   */
  async getWidgetState() {
    return await this._request("ui/get-state", {});
  }

  /**
   * Set widget state on the host.
   */
  async setWidgetState(state) {
    return await this._request("ui/set-state", {
      state,
    });
  }

  /**
   * Get host capabilities.
   */
  async getHostCapabilities() {
    try {
      return await this._request("ui/get-host-capabilities", {});
    } catch {
      // Host may not support this - return empty capabilities
      return {};
    }
  }

  /**
   * Request a specific display mode (expanded, inline, etc.)
   */
  async requestDisplayMode(mode) {
    try {
      return await this._request("ui/request-display-mode", { mode });
    } catch {
      // Not supported by host - that's OK
    }
  }

  /**
   * Open an external URL.
   */
  async openExternal(url) {
    try {
      return await this._request("ui/open-external", { url });
    } catch {
      // Fallback: open in new tab
      window.open(url, "_blank", "noopener");
    }
  }

  /**
   * Send a follow-up message to the model.
   */
  async sendFollowUpMessage(message) {
    try {
      return await this._request("ui/send-follow-up-message", { message });
    } catch {
      // Not supported - that's OK
    }
  }

  /**
   * Handle incoming JSON-RPC messages from host.
   */
  _handleMessage(event) {
    const data = event.data;

    // Only process JSON-RPC messages
    if (!data || data.jsonrpc !== "2.0") {
      return;
    }

    // Handle responses to our requests
    if (data.id !== undefined && data.id !== null) {
      const pending = this._pendingRequests.get(data.id);
      if (pending) {
        this._pendingRequests.delete(data.id);
        if (data.error) {
          pending.reject(new Error(data.error.message || "Request failed"));
        } else {
          pending.resolve(data.result);
        }
      }
      return;
    }

    // Handle notifications/requests from host
    if (data.method) {
      const handler = this._handlers.get(data.method);
      if (handler) {
        try {
          const result = handler(data.params || {});
          if (result !== undefined && data.id !== undefined && data.id !== null) {
            this._sendResult(data.id, result);
          }
        } catch (error) {
          if (data.id !== undefined && data.id !== null) {
            this._sendError(data.id, error.message || "Handler error");
          }
        }
      } else if (data.id !== undefined && data.id !== null) {
        this._sendError(data.id, "Method not supported");
      }
    }
  }

  /**
   * Register a handler for a host-to-widget message.
   */
  on(method, handler) {
    this._handlers.set(method, handler);
  }

  /**
   * Send a tool result to the host.
   * This is used when the widget has computed data that should be
   * shared back to the model.
   */
  sendToolResult(toolCallId, result) {
    this._notify("ui/tool-result", {
      toolCallId,
      result,
    });
  }

  /**
   * Internal: Send a JSON-RPC request and wait for response.
   */
  _request(method, params) {
    return new Promise((resolve, reject) => {
      const id = ++this._requestId;
      this._pendingRequests.set(id, { resolve, reject });

      const message = {
        jsonrpc: "2.0",
        id,
        method,
        params,
      };

      // Send to host via postMessage
      if (window.parent !== window) {
        window.parent.postMessage(message, "*");
      } else {
        // Fallback for standalone mode - no host
        this._pendingRequests.delete(id);
        reject(new Error("No host connection available"));
      }
    });
  }

  /**
   * Internal: Send a JSON-RPC notification (no response expected).
   */
  _notify(method, params) {
    const message = {
      jsonrpc: "2.0",
      method,
      params,
    };

    if (window.parent !== window) {
      window.parent.postMessage(message, "*");
    }
  }

  /**
   * Internal: Send a JSON-RPC result.
   */
  _sendResult(id, result) {
    const message = {
      jsonrpc: "2.0",
      id,
      result,
    };

    if (window.parent !== window) {
      window.parent.postMessage(message, "*");
    }
  }

  /**
   * Internal: Send a JSON-RPC error.
   */
  _sendError(id, errorMessage) {
    const message = {
      jsonrpc: "2.0",
      id,
      error: {
        code: -32000,
        message: errorMessage,
      },
    };

    if (window.parent !== window) {
      window.parent.postMessage(message, "*");
    }
  }
}

// Export the bridge
export const bridge = new Bridge();
