# Edgeflow dashboard

Use the [one-terminal launcher](../README.md#run-locally-from-vs-code) to start the React app and the local CDN together. It sets the public gateway URL and prints a temporary admin token.

## Separate development processes

1. From Backend, run `.\.venv\Scripts\python.exe -m scripts.gateway_demo --serve --sample`.
2. Set VITE_API_BASE_URL in frontend/.env.local to the printed gateway origin. The gateway uses an ephemeral port, so update the URL after a restart.
3. From frontend, run `npm.cmd ci` on first setup and `npm.cmd run dev -- --strictPort` to start Vite. The gateway allows the configured development origin. Open the URL printed by Vite.
4. Select Admin access and enter the token from the gateway terminal. Never add admin credentials to Vite configuration. End the session before restarting the demo.

API calls use src/services/api.js. If VITE_API_BASE_URL is blank, requests use the page origin. The default Leaflet layer uses bundled Natural Earth data. If you already have local OpenStreetMap raster tiles, set VITE_OSM_TILE_PATH to a same-origin template such as /tiles/{z}/{x}/{y}.png and supply the files under public/tiles. No online tile server is configured.

Run `npm.cmd run lint` and `npm.cmd run build` in this directory. The [Phase 5 review](../docs/phase-5-review.md) covers browser testing and data interpretation.
