// Vitest のテスト設定（test キー）を型付きで扱うため vitest/config の defineConfig を使う。
import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

// Vite の設定。React プラグインと Vitest のテスト設定を含む。
export default defineConfig({
  plugins: [react()],
  test: {
    // jsdom 上で DOM を扱うテストを実行する
    environment: "jsdom",
    // describe/it/expect などをグローバルに使えるようにする
    globals: true,
    // 各テスト実行前に読み込むセットアップファイル
    setupFiles: "./src/setupTests.ts",
  },
});
