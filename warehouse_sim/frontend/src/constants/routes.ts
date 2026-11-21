import type { CanonicalZoneId, ZoneSlug } from '../types/warehouse';

export interface ZoneRouteMeta {
  slug: ZoneSlug;
  zoneId: CanonicalZoneId;
  path: string;
  shortLabel: string;
  label: string;
  zoneNumber: number;
}

export const ORDER_TIMELINE_PATH = '/orders';
export const STATISTICS_PATH = '/statistics';

export const ZONE_ROUTES: ZoneRouteMeta[] = [
  {
    slug: 'high-bay',
    zoneId: 'ZONE_1_HIGH_BAY',
    path: '/zones/high-bay',
    shortLabel: 'Z1 High Bay',
    label: 'High Bay Reserve',
    zoneNumber: 1,
  },
  {
    slug: 'repacking',
    zoneId: 'ZONE_2_REPACKING',
    path: '/zones/repacking',
    shortLabel: 'Z2 Repacking',
    label: 'Repacking Stations',
    zoneNumber: 2,
  },
  {
    slug: 'picking-reserve',
    zoneId: 'ZONE_3_SCP_RESERVE',
    path: '/zones/picking-reserve',
    shortLabel: 'Z3 Picking Reserve',
    label: 'Picking Reserve',
    zoneNumber: 3,
  },
  {
    slug: 'picking',
    zoneId: 'ZONE_4_PICKING',
    path: '/zones/picking',
    shortLabel: 'Z4 Picking',
    label: 'Picking Stations',
    zoneNumber: 4,
  },
  {
    slug: 'shipping-buffer',
    zoneId: 'ZONE_5_SHIPPING_BUFFER',
    path: '/zones/shipping-buffer',
    shortLabel: 'Z5 Shipping',
    label: 'Shipping Buffer',
    zoneNumber: 5,
  },
];

const ZONE_ROUTE_BY_SLUG: Record<ZoneSlug, ZoneRouteMeta> = {
  'high-bay': ZONE_ROUTES[0],
  repacking: ZONE_ROUTES[1],
  'picking-reserve': ZONE_ROUTES[2],
  picking: ZONE_ROUTES[3],
  'shipping-buffer': ZONE_ROUTES[4],
};

const ZONE_ROUTE_BY_TYPE: Record<string, ZoneRouteMeta> = {
  HIGH_BAY: ZONE_ROUTES[0],
  ZONE_1: ZONE_ROUTES[0],
  ZONE_1_HIGH_BAY: ZONE_ROUTES[0],
  REPACKING: ZONE_ROUTES[1],
  ZONE_2: ZONE_ROUTES[1],
  ZONE_2_REPACKING: ZONE_ROUTES[1],
  SCP_RESERVE: ZONE_ROUTES[2],
  PICKING_RESERVE: ZONE_ROUTES[2],
  ZONE_3: ZONE_ROUTES[2],
  ZONE_3_SCP_RESERVE: ZONE_ROUTES[2],
  PICKING: ZONE_ROUTES[3],
  ZONE_4: ZONE_ROUTES[3],
  ZONE_4_PICKING: ZONE_ROUTES[3],
  SHIPPING_BUFFER: ZONE_ROUTES[4],
  ZONE_5: ZONE_ROUTES[4],
  ZONE_5_SHIPPING_BUFFER: ZONE_ROUTES[4],
};

/** Resolve metadata for a canonical frontend zone route slug. */
export function getZoneMetaBySlug(slug: ZoneSlug): ZoneRouteMeta {
  const meta = ZONE_ROUTE_BY_SLUG[slug];
  if (!meta) {
    throw new Error(`Unknown zone slug: ${slug}`);
  }
  return meta;
}

/** Resolve route metadata from any ZoneCard zoneType or canonical zone identifier. */
export function getZoneRouteMetaByType(zoneType: string): ZoneRouteMeta {
  const normalized = zoneType.trim().toUpperCase().replace(/-/g, '_');
  const meta = ZONE_ROUTE_BY_TYPE[normalized];
  if (!meta) {
    throw new Error(`Unknown zone type: ${zoneType}`);
  }
  return meta;
}

/** Resolve the client-side route path for a zoneType or canonical zone identifier. */
export function getZoneRouteByType(zoneType: string): string {
  return getZoneRouteMetaByType(zoneType).path;
}
