export interface StopNode {
  id: string;
  name: string;
  lat: number;
  lon: number;
  role: "origin" | "trunk_stop" | "transfer_hub" | "destination";
  modes: string[];
}

export interface PlacePoint {
  id: string;
  name: string;
  lat: number;
  lon: number;
  address: string;
}

export interface PlaceSearchResponse {
  query: string;
  provider: string;
  results: PlacePoint[];
}

export interface PlaceReverseResponse {
  provider: string;
  place: PlacePoint;
}

export interface SegmentState {
  from_id: string;
  to_id: string;
  distance_km: number;
  base_duration_min: number;
  traffic_delay_min: number;
  effective_duration_min: number;
  source:
    | "google_routes_live"
    | "aws_location_routes"
    | "tomtom_live"
    | "osrm_road_live"
    | "baseline_fallback";
}

export interface WeatherSnapshot {
  temperature_c: number;
  relative_humidity_pct: number;
  dew_point_c: number;
  wind_speed_kmh: number;
  visibility_m: number;
  fog_risk: "clear" | "haze" | "moderate_fog" | "dense_fog";
  precipitation_mm?: number;
  condition?: string;
  aqi?: number | null;
  elevation_origin_m?: number | null;
  elevation_dest_m?: number | null;
  elevation_gain_m?: number;
  terrain_grade_pct?: number;
  air_quality_source?: string | null;
  elevation_source?: string | null;
  source: "google_weather" | "open_meteo" | "baseline_fallback";
}

export interface CostItem {
  label: string;
  amount_inr: number;
  mode: string;
  mahalakshmi_waived: boolean;
}

export interface CostBreakdown {
  trunk_sunk_inr: number;
  extra_cost_inr: number;
  total_cost_inr: number;
  cost_range_inr: [number, number];
  formula: string;
  items: CostItem[];
  cost_per_minute_saved: number | null;
}

export interface RideCheapQuote {
  provider: string;
  vehicle_type: "bike_taxi" | "auto" | "cab";
  estimated_fare_inr: number;
  fare_band_inr: [number, number];
  estimated_duration_min: number;
  distance_km: number;
  pricing_label: "Traffic-Adjusted Tariff Estimate" | "ONDC Hook Ready";
  deep_link_uri: string;
  is_cheapest: boolean;
  night_safe: boolean;
  luggage_friendly: boolean;
}

export interface RideAppLink {
  provider: string;
  estimated_fare_inr: number;
  pricing_label: "Traffic-Adjusted Tariff Estimate" | "ONDC Hook Ready";
  deep_link_uri: string;
}

export interface RideCategoryGroup {
  vehicle_type: "bike_taxi" | "auto" | "cab";
  category_name: string;
  providers: string[];
  fare_range_inr: [number, number];
  duration_range_min: [number, number];
  distance_km: number;
  is_cheapest: boolean;
  night_safe: boolean;
  luggage_friendly: boolean;
  provider_links: RideAppLink[];
}

export interface RouteHop {
  step_number: number;
  from_code: string;
  to_code: string;
  from_id: string;
  from_name: string;
  to_id: string;
  to_name: string;
  mode: string;
  bus_or_service: string;
  distance_km: number;
  duration_min: number;
  duration_range_min: [number, number];
  traffic_delay_min: number;
  traffic_status: "clear" | "moderate" | "heavy";
  wait_min: number;
  depart_offset_min: number;
  arrive_offset_min: number;
  depart_time: string;
  depart_window: string;
  arrive_time: string;
  arrive_window: string;
  fare_inr: number;
  mahalakshmi_waived: boolean;
  geometry: [number, number][];
  instructions?: string[];
}

export type PrimaryMode =
  | "bus"
  | "ridecheap"
  | "metro"
  | "mmts"
  | "train"
  | "airplane"
  | "ship"
  | "car";

export interface RouteOption {
  id: string;
  name: string;
  primary_mode: PrimaryMode;
  strategy:
    | "usual_trunk"
    | "direct_lateral"
    | "split_lateral"
    | "ridecheap_switch"
    | "metro_rail"
    | "mmts_rail"
    | "train"
    | "airplane"
    | "ship";
  badge: "Cheapest" | "Smart Value" | "Fastest" | "Baseline" | null;
  stops: string[];
  polyline: [number, number][];
  expected_duration_min: number;
  duration_range_min: [number, number];
  meat_min: number;
  minutes_saved_vs_baseline: number;
  catch_probability: number;
  cost: CostBreakdown;
  hops: RouteHop[];
  ridecheap_quote: RideCheapQuote | null;
  drop_stop_id?: string | null;
  drop_stop_name?: string | null;
  drop_ridecheap?: RideCheapQuote | null;
  drop_ridecheap_options?: RideCheapQuote[];
  drop_ridecheap_groups?: RideCategoryGroup[];
  data_authenticity?:
    | "Verified GTFS"
    | "Live Transit API"
    | "Live Airline API"
    | "Open Dataset Timetable"
    | "Live Road + Tariff"
    | "Hub-Anchored Estimate";
  notes: string;
}

export interface SwitchDecision {
  should_switch: boolean;
  recommended_stop_id: string | null;
  recommended_stop_name: string | null;
  headline: string;
  reason: string;
  net_minutes_saved: number;
  catch_probability: number;
  cost_per_minute_saved: number | null;
  recommended_option_id: string | null;
  fallback_ridecheap: RideCheapQuote | null;
}

export interface OptimizeRequest {
  origin_id: string;
  destination_id: string;
  origin_place?: PlacePoint | null;
  destination_place?: PlacePoint | null;
  trunk_ticket_paid: number;
  mahalakshmi_eligible: boolean;
  max_extra_budget: number;
  luggage_mode: boolean;
  night_safety: boolean;
  departure_time?: string | null;
}

export interface OptimizeResponse {
  origin: StopNode;
  destination: StopNode;
  stops: StopNode[];
  segments: SegmentState[];
  weather: WeatherSnapshot;
  routes: RouteOption[];
  switch_decision: SwitchDecision;
  ridecheap_options: RideCheapQuote[];
  ridecheap_groups: RideCategoryGroup[];
  data_sources: string[];
  realtime_note?: string;
}

export interface NearestStopCandidate {
  stop: StopNode;
  straight_km: number;
  road_km: number;
  eta_range_min: [number, number];
}

export interface NearestStopsResponse {
  user_lat: number;
  user_lon: number;
  nearest_stop: NearestStopCandidate;
  stops_ranked: NearestStopCandidate[];
}
