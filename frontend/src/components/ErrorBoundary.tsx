import { Component, type ErrorInfo, type ReactNode } from "react";

interface ErrorBoundaryProps {
  children: ReactNode;
}

interface ErrorBoundaryState {
  error: Error | null;
}

/**
 * Stops a render-time crash from blanking the whole app and offers a recovery
 * path. Error details stay generic (no stack trace / no payload in the DOM).
 */
export default class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    // Structured logger on the backend only; the browser keeps a short message.
    console.error("ui.render_error", error.message, info.componentStack?.slice(0, 200));
  }

  private handleRetry = (): void => {
    this.setState({ error: null });
  };

  render(): ReactNode {
    if (this.state.error) {
      return (
        <section className="state state--error" role="alert">
          <h2>页面渲染出错</h2>
          <p className="muted">
            已阻止整页白屏。可以重试；若仍失败，请刷新页面或回到分析工作台。
          </p>
          <div className="button-row">
            <button type="button" className="button button--primary" onClick={this.handleRetry}>
              重试
            </button>
            <a className="button button--ghost" href="/analysis">
              返回分析页
            </a>
          </div>
        </section>
      );
    }
    return this.props.children;
  }
}
