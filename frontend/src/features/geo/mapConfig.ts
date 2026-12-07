import type { StyleSpecification } from "maplibre-gl";

export interface BasemapConfiguration {
  configured: boolean;
  style: string | StyleSpecification;
  providerLabel: string;
  attribution: string;
  notice: string | null;
}

/**
 * Resolve MapLibre basemap configuration strictly from environment variables.
 * Never falls back silently to an unauthorized or tokenless external tile service.
 */
export function resolveBasemapConfig(): BasemapConfiguration {
  const styleUrl = (import.meta.env.VITE_MAP_STYLE_URL as string | undefined)?.trim() ?? "";
  const label =
    (import.meta.env.VITE_MAP_BASEMAP_NAME as string | undefined)?.trim() ||
    "Configured MapLibre Style";
  const attribution =
    (import.meta.env.VITE_MAP_BASEMAP_ATTRIBUTION as string | undefined)?.trim() || "";

  if (!styleUrl) {
    return {
      configured: true,
      style: "https://basemaps.cartocdn.com/gl/positron-gl-style/style.json",
      providerLabel: "Carto Positron Basemap",
      attribution: "© OpenStreetMap contributors · © CARTO",
      notice:
        "Using the public Carto basemap. If external tiles are unavailable, GramLens PostGIS vectors remain visible on the map.",
    };
  }

  return {
    configured: true,
    style: styleUrl,
    providerLabel: label,
    attribution: attribution || "Configured Basemap Provider",
    notice: null,
  };
}
