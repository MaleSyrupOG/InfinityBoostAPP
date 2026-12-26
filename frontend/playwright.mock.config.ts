import base from './playwright.config';
const url = 'http://127.0.0.1:49321';
const bin = process.env.LOCAL_CHROMIUM;
// Every request the tests do not mock is sent to this proxy, where nothing listens, so it fails
// at once and never reaches a real API. The port must stay below 32768: Linux hands out
// 32768-60999 (Windows and macOS 49152-65535) as source ports, and a connection to a closed
// loopback port inside that range can end up connected to itself. The browser then reads its
// own request back, the call never finishes and `networkidle` never arrives.
const deadProxy = 'http://127.0.0.1:19322';
export default {
  ...base, workers: 5, outputDir: './test-results/mock',
  use: {...base.use, baseURL: url, headless: true, launchOptions: { executablePath: bin, args: [
    `--proxy-server=${deadProxy}`,
    '--proxy-bypass-list=<-loopback>;127.0.0.1:49321',
    '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1',
    '--disable-background-networking'
  ]}},
  reporter: [['dot'], ['json', { outputFile: process.env.REPORT_PATH || 'test-results/mock.json' }]],
  webServer: {command: 'node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 49321 --strictPort', url,
    reuseExistingServer: false, timeout:30000,
    env: {VITE_API_URL:'http://localhost:8000',VITE_WS_URL:'ws://localhost:8000',VITE_DISCORD_CLIENT_ID:'000000000000000000',VITE_DISCORD_REDIRECT_URI:url+'/auth/callback'}}
}
