import { render, screen } from "@testing-library/react";
import { describe, it, expect } from "vitest";
import App from "./App";

// App コンポーネントのレンダリングテスト。
describe("App", () => {
  it("見出しが表示される", () => {
    render(<App />);
    // level 1 の見出しに想定のテキストが存在することを確認する
    const heading = screen.getByRole("heading", {
      level: 1,
      name: "Frontend Template",
    });
    expect(heading).toBeInTheDocument();
  });
});
