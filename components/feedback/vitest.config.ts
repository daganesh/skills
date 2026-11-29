import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

export default defineConfig({
  plugins: [react()],
  // Web test files choose jsdom themselves with a `@vitest-environment` comment.
  test: { include: ['tests/**/*.test.{ts,tsx}'], environment: 'node' },
});
