import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '.', '');
  const allowedHosts = env.BUGPREDICTOR_VITE_ALLOWED_HOSTS
    ?.split(',')
    .map((host) => host.trim())
    .filter(Boolean);
  return {
    plugins: [react()],
    server: {
      allowedHosts,
      proxy: {
        '/api': 'http://127.0.0.1:5000',
        '/health': 'http://127.0.0.1:5000',
      },
    },
  };
});
