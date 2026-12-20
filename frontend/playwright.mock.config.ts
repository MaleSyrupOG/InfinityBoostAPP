import base from './playwright.config';
const url = 'http://127.0.0.1:49321';
const bin = process.env.LOCAL_CHROMIUM;
export default {
  ...base, workers: 5, outputDir: './test-results/mock',
  use: {...base.use, baseURL: url, headless: true, launchOptions: { executablePath: bin, args: [
    '--proxy-server=http://127.0.0.1:49322',
    '--proxy-bypass-list=<-loopback>;127.0.0.1:49321',
    '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1',
    '--disable-background-networking'
  ]}},
  reporter: [['dot'], ['json', { outputFile: process.env.REPORT_PATH || 'test-results/mock.json' }]],
  webServer: {command: 'node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 49321 --strictPort', url,
    reuseExistingServer: false, timeout:30000,
    env: {VITE_API_URL:'http://localhost:8000',VITE_WS_URL:'ws://localhost:8000',VITE_DISCORD_CLIENT_ID:'000000000000000000',VITE_DISCORD_REDIRECT_URI:url+'/auth/callback'}}
}
