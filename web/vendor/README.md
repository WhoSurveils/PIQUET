# Vendored libraries

- `maplibre-gl-5.6.0.js` and `maplibre-gl-5.6.0.css`: MapLibre GL JS 5.6.0, BSD-3-Clause (`maplibre-gl-LICENSE.txt`).
  These are `dist/maplibre-gl.js` and `dist/maplibre-gl.css` from the npm package maplibre-gl@5.6.0, unchanged.
  The tarball's sha512 matched the registry's: `sha512-7TuHMozUC4rlIp08bSsxCixFn18P24otrlZU/7UGCO5RufFTJadFzauTrvBHr9FB67MbJ6nvFXEftGd0bUl4Iw==`.
  The street maps use it to draw OpenFreeMap's tiles (OpenStreetMap data, free, no key).
- `milsymbol-3.0.5.js`: milsymbol 3.0.5 by Måns Beckman, MIT (`milsymbol-LICENSE.txt`). This is `dist/milsymbol.js` from the
  npm package milsymbol@3.0.5, unchanged. The tarball's sha512 matched the registry's:
  `sha512-LKEj0wnHIWwpdazKxwFie+h5NIEz9ezD0BoHaZXceMh3sbhGL8oMUQU7gjoVorYdKtdWaQTYpUEMxaorX/2SjQ==`.
  The maps use it to draw NATO / MIL-STD-2525 symbols, loaded only when a map with symbols is first shown.
- `mgrs-2.2.0.js`: mgrs 2.2.0 (proj4js), MIT (`mgrs-LICENSE.txt`). This is `dist/mgrs.min.js` from the npm package mgrs@2.2.0,
  unchanged. The tarball's sha512 matched the registry's:
  `sha512-BHeewhEJ1n2MOFKvGXFPMxgfczWArFGltBYSZ+JTzlNfHSwJ7gEsXGXFjaU619yLmpmtyoLHu+d8Sd6ACsd0QA==`.
  The maps use it for MGRS references (a spot tapped and held, Go to), loaded the first time one is needed.
- `satellite-5.0.0.js`: satellite.js 5.0.0 by Shashwat Kandadai and UCSC, MIT (`satellite-LICENSE.txt`). This is
  `dist/satellite.min.js` from the npm package satellite.js@5.0.0, unchanged. The tarball's sha512 matched the registry's:
  `sha512-ie3yiJ2LJAJIhVUKdYhgp7V0btXKAMImDjRnuaNfJGl8rjwP2HwVIh4HLFcpiXYEiYwXc5fqh5+yZqCe6KIwWw==`.
  The maps use it to work out where each satellite is from CelesTrak's orbital elements (SGP4), on the device, loaded the
  first time the Satellites layer is shown.
