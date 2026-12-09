CREATE OR REPLACE VIEW workspace.restaurant_ai_demo.mv_restaurant_ops
WITH METRICS
LANGUAGE YAML
AS $$
version: 1.1
source: workspace.restaurant_ai_demo.fact_restaurant_day
comment: Certified restaurant performance metrics for US company and franchise restaurants, including the operational KPIs used to measure the AI suite rollout (AI cook projections, recommended ordering,
  AI Coach, AI kitchen display, voice AI).
joins:
- name: dim_restaurant
  source: workspace.restaurant_ai_demo.dim_restaurant
  "on": source.restaurant_id = dim_restaurant.restaurant_id
dimensions:
- name: business_date
  expr: source.business_date
  display_name: Business Date
  synonyms:
  - date
  - day
  - trading day
- name: business_week
  expr: DATE_TRUNC('WEEK', source.business_date)
  display_name: Business Week
  comment: Monday-start week.
  synonyms:
  - week
  - weekly
- name: business_month
  expr: DATE_TRUNC('MONTH', source.business_date)
  display_name: Business Month
  synonyms:
  - month
  - period
  - monthly
- name: promo_name
  expr: COALESCE(source.promo_name, 'No National Promo')
  display_name: National Promo / LTO
  synonyms:
  - LTO
  - limited time offer
  - promotion
  - campaign
- name: is_promo_day
  expr: source.is_promo_day
  display_name: Promo Day
- name: ai_status
  expr: source.ai_status
  display_name: AI Status
  comment: "'AI Live' once the AI suite is live in the restaurant, otherwise 'Pre-AI'."
  synonyms:
  - AI status
  - AI live
  - live on AI
  - rollout status
- name: is_voice_ai_live
  expr: source.is_voice_ai_live
  display_name: Voice AI Live
  synonyms:
  - voice ordering live
  - AI drive-thru
- name: weeks_since_ai_go_live
  expr: CAST(FLOOR(source.days_since_ai_go_live / 7) AS INT)
  display_name: Weeks Since AI Go-Live
  synonyms:
  - weeks live
  - time on AI
  - ramp week
- name: restaurant_id
  expr: dim_restaurant.restaurant_id
  display_name: Restaurant Number
  synonyms:
  - store number
  - unit number
- name: restaurant_name
  expr: dim_restaurant.restaurant_name
  display_name: Restaurant
  synonyms:
  - store
  - location
  - unit
- name: city
  expr: dim_restaurant.city
  display_name: City
- name: state
  expr: dim_restaurant.state
  display_name: State
- name: region
  expr: dim_restaurant.region
  display_name: Region
  synonyms:
  - market
  - division
  - area
- name: ownership_type
  expr: dim_restaurant.ownership_type
  display_name: Ownership
  synonyms:
  - company vs franchise
  - operator type
- name: franchise_group
  expr: dim_restaurant.franchise_group
  display_name: Franchise Group
  synonyms:
  - franchisee
  - operator
  - franchise partner
- name: restaurant_format
  expr: dim_restaurant.restaurant_format
  display_name: Restaurant Format
  synonyms:
  - format
  - drive-thru type
- name: ai_rollout_wave
  expr: dim_restaurant.ai_rollout_wave
  display_name: AI Rollout Wave
  comment: Wave 1 (Mar 2026), Wave 2 (Jun 2026), Wave 3 (Sep 2026) or Not Yet Live (control group).
  synonyms:
  - wave
  - cohort
  - rollout group
  - deployment wave
measures:
- name: total_net_sales
  expr: SUM(source.net_sales)
  display_name: Total Net Sales
  comment: Net sales in USD after discounts, before tax.
  synonyms:
  - sales
  - revenue
  - net revenue
  - top line
  format:
    type: currency
    currency_code: USD
    decimal_places:
      type: max
      places: 2
- name: total_transactions
  expr: SUM(source.transactions)
  display_name: Total Transactions
  comment: Guest checks / orders.
  synonyms:
  - traffic
  - orders
  - guest counts
  - checks
  - tickets
  format:
    type: number
    decimal_places:
      type: max
      places: 0
- name: average_check
  expr: SUM(source.net_sales) / NULLIF(SUM(source.transactions), 0)
  display_name: Average Check
  comment: Net sales per transaction.
  synonyms:
  - avg check
  - AOV
  - average ticket
  - check average
  format:
    type: currency
    currency_code: USD
    decimal_places:
      type: max
      places: 2
- name: comp_sales_growth
  expr: SUM(source.net_sales) FILTER (WHERE source.is_comp_day) / NULLIF(SUM(source.ly_net_sales) FILTER (WHERE source.is_comp_day), 0) - 1
  display_name: Comp Sales Growth
  comment: Same-store sales growth vs the same weekday last year, comp-eligible restaurant days only.
  synonyms:
  - SSS
  - same store sales
  - comps
  - comp sales
  - SSSG
  format:
    type: percentage
    decimal_places:
      type: max
      places: 1
- name: comp_transaction_growth
  expr: SUM(source.transactions) FILTER (WHERE source.is_comp_day) / NULLIF(SUM(source.ly_transactions) FILTER (WHERE source.is_comp_day), 0) - 1
  display_name: Comp Transaction Growth
  comment: Same-store transaction (traffic) growth vs last year.
  synonyms:
  - comp traffic
  - same store traffic
  - traffic growth
  format:
    type: percentage
    decimal_places:
      type: max
      places: 1
- name: digital_sales_mix
  expr: SUM(source.digital_sales) / NULLIF(SUM(source.net_sales), 0)
  display_name: Digital Sales Mix
  comment: Share of net sales from app, web and delivery channels.
  synonyms:
  - digital mix
  - digital penetration
  format:
    type: percentage
    decimal_places:
      type: max
      places: 1
- name: sales_per_restaurant_day
  expr: SUM(source.net_sales) / NULLIF(COUNT(1), 0)
  display_name: Sales Per Restaurant Day
  comment: Average daily net sales per restaurant (daily AUV).
  synonyms:
  - average daily sales
  - daily AUV
  - sales per store per day
  format:
    type: currency
    currency_code: USD
    decimal_places:
      type: max
      places: 2
- name: transactions_per_restaurant_day
  expr: SUM(source.transactions) / NULLIF(COUNT(1), 0)
  display_name: Transactions Per Restaurant Day
  comment: Average daily transactions per restaurant.
  synonyms:
  - daily traffic per store
  - transactions per store per day
  format:
    type: number
    decimal_places:
      type: max
      places: 0
- name: total_dt_cars
  expr: SUM(source.dt_cars)
  display_name: Total DT Cars
  synonyms:
  - drive-thru cars
  - car count
  - DT volume
  format:
    type: number
    decimal_places:
      type: max
      places: 0
- name: avg_dt_service_seconds
  expr: SUM(source.dt_service_seconds_total) / NULLIF(SUM(source.dt_cars), 0)
  display_name: Avg DT Service Seconds
  comment: Average drive-thru total experience time in seconds (car-weighted).
  synonyms:
  - speed of service
  - SOS
  - drive-thru time
  - DT time
  - OEPE
  format:
    type: number
    decimal_places:
      type: max
      places: 0
- name: dt_under_target_rate
  expr: SUM(source.dt_cars_under_target) / NULLIF(SUM(source.dt_cars), 0)
  display_name: DT Under Target Rate
  comment: Share of drive-thru cars served within the 240-second demo target.
  synonyms:
  - percent under target
  - DT target hit rate
  format:
    type: percentage
    decimal_places:
      type: max
      places: 1
- name: total_voice_ai_orders
  expr: SUM(source.voice_ai_orders)
  display_name: Total Voice AI Orders
  synonyms:
  - voice orders
  - AI drive-thru orders
  format:
    type: number
    decimal_places:
      type: max
      places: 0
- name: voice_ai_containment_rate
  expr: SUM(source.voice_ai_orders_no_handoff) / NULLIF(SUM(source.voice_ai_orders), 0)
  display_name: Voice AI Containment Rate
  comment: Share of voice AI orders completed without a team member taking over.
  synonyms:
  - containment
  - voice AI completion rate
  - no handoff rate
  format:
    type: percentage
    decimal_places:
      type: max
      places: 1
- name: cook_forecast_accuracy
  expr: 1 - SUM(source.cook_plan_abs_error_pieces) / NULLIF(SUM(source.chicken_demand_pieces), 0)
  display_name: Cook Forecast Accuracy
  comment: 1 minus weighted absolute % error of the cook plan vs actual chicken demand.
  synonyms:
  - cook projection accuracy
  - forecast accuracy
  - cook plan accuracy
  - WAPE
  format:
    type: percentage
    decimal_places:
      type: max
      places: 1
- name: chicken_waste_pct
  expr: SUM(source.chicken_waste_pieces) / NULLIF(SUM(source.cook_plan_pieces), 0)
  display_name: Chicken Waste %
  comment: Share of cooked chicken pieces discarded.
  synonyms:
  - waste
  - food waste
  - waste rate
  - throwaway
  format:
    type: percentage
    decimal_places:
      type: max
      places: 1
- name: total_chicken_waste_cost
  expr: SUM(source.chicken_waste_cost)
  display_name: Total Chicken Waste Cost
  synonyms:
  - waste dollars
  - waste cost
  format:
    type: currency
    currency_code: USD
    decimal_places:
      type: max
      places: 2
- name: chicken_waste_cost_per_restaurant_day
  expr: SUM(source.chicken_waste_cost) / NULLIF(COUNT(1), 0)
  display_name: Chicken Waste Cost Per Restaurant Day
  comment: Average daily cost of discarded chicken per restaurant.
  synonyms:
  - daily waste cost per store
  - waste dollars per store per day
  format:
    type: currency
    currency_code: USD
    decimal_places:
      type: max
      places: 2
- name: stockout_minutes_per_restaurant_day
  expr: SUM(source.stockout_minutes) / NULLIF(COUNT(1), 0)
  display_name: Stockout Minutes Per Restaurant Day
  comment: Average minutes per restaurant-day that a core chicken product was unavailable.
  synonyms:
  - stockouts
  - out of stock minutes
  - availability
  format:
    type: number
    decimal_places:
      type: max
      places: 0
- name: labor_pct_of_sales
  expr: SUM(source.labor_cost) / NULLIF(SUM(source.net_sales), 0)
  display_name: Labor % Of Sales
  synonyms:
  - labor %
  - labor percent
  - labor cost ratio
  format:
    type: percentage
    decimal_places:
      type: max
      places: 1
- name: sales_per_labor_hour
  expr: SUM(source.net_sales) / NULLIF(SUM(source.labor_hours), 0)
  display_name: Sales Per Labor Hour
  synonyms:
  - SPLH
  - labor productivity
  format:
    type: currency
    currency_code: USD
    decimal_places:
      type: max
      places: 2
- name: refund_rate
  expr: SUM(source.refund_orders) / NULLIF(SUM(source.transactions), 0)
  display_name: Refund Rate
  comment: Share of orders refunded (proxy for order accuracy).
  synonyms:
  - refunds
  - order accuracy issues
  - refund %
  format:
    type: percentage
    decimal_places:
      type: max
      places: 1
- name: osat_top_box_pct
  expr: SUM(source.osat_top_box) / NULLIF(SUM(source.osat_surveys), 0)
  display_name: OSAT Top Box %
  comment: Share of guest surveys rating overall satisfaction in the top box.
  synonyms:
  - OSAT
  - guest satisfaction
  - CSAT
  - top box
  format:
    type: percentage
    decimal_places:
      type: max
      places: 1
- name: coach_action_rate
  expr: SUM(source.coach_recs_actioned) / NULLIF(SUM(source.coach_recs_shown), 0)
  display_name: Coach Action Rate
  comment: Share of AI Coach recommendations a manager acted on.
  synonyms:
  - AI Coach adoption
  - coach usage
  - recommendation action rate
  format:
    type: percentage
    decimal_places:
      type: max
      places: 1
- name: rec_order_acceptance_rate
  expr: SUM(source.rec_order_lines_accepted) / NULLIF(SUM(source.rec_order_lines_suggested), 0)
  display_name: Rec Order Acceptance Rate
  comment: Share of AI recommended-order lines accepted as suggested.
  synonyms:
  - recommended ordering adoption
  - suggested order acceptance
  format:
    type: percentage
    decimal_places:
      type: max
      places: 1
- name: restaurant_days
  expr: COUNT(1)
  display_name: Restaurant Days
  format:
    type: number
    decimal_places:
      type: max
      places: 0
- name: restaurant_count
  expr: COUNT(DISTINCT source.restaurant_id)
  display_name: Restaurant Count
  synonyms:
  - stores
  - number of restaurants
  - unit count
  - store count
  format:
    type: number
    decimal_places:
      type: max
      places: 0
- name: ai_adoption_rate
  expr: (SUM(source.coach_recs_actioned) + SUM(source.rec_order_lines_accepted)) / NULLIF(SUM(source.coach_recs_shown) + SUM(source.rec_order_lines_suggested), 0)
  display_name: AI Adoption Rate
  comment: Blended adoption of AI Coach and recommended ordering - the leading indicator for AI value.
  synonyms:
  - AI adoption
  - adoption rate
  - AI usage
  - AI utilization
  format:
    type: percentage
    decimal_places:
      type: max
      places: 1
$$
