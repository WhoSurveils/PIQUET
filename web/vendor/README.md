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
- `icons/lucide.json`: the icon drawings of Lucide 1.93.0, ISC (`icons/LICENSE-lucide.txt`), from the npm package
  lucide-static@1.93.0 (`icon-nodes.json` and `tags.json`). The tarball's sha512 matched the registry's:
  `sha512-8DDSwY2UG8jX19WMYLoLbpKphvJiRDcTua4E6S/vk6/HeMh6HupR49I5+UwYzIHvzS54Uoj+m719+O3cwzv09w==`.
  Artwork only, no code: each icon's name, its drawing (paths, circles, lines and the like, nothing else) and its tags.
  The Studio's Symbols & Icons panel shows them under Lucide, loaded the first time they are shown or searched.
- `icons/tabler.json`: the outline icon drawings of Tabler Icons 3.59.0 by Paweł Kuna, MIT (`icons/LICENSE-tabler.txt`), from
  the npm package @tabler/icons@3.59.0 (`tabler-nodes-outline.json` and `icons.json`). The tarball's sha512 matched the
  registry's: `sha512-NKtHK6GgS2Q6ZwG7PuWyW4omrB57EgxfU202OM6SH6HYff176egrf9k990Q9Ccz7FODPfEMMaA+iPqN6jNiM+w==`.
  Artwork only, as above, with each icon's tags and category. Shown under Tabler in the same panel.
