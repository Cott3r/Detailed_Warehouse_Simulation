# Interface Requirements Specification: Warehouse System & Repacking Optimization Solver

**Document Version:** 1.0  
**Context:** Master Thesis — *Predictive Warehouse Rescheduling: Classical Algorithms vs. AI Approaches*  
**Operation:** Repacking / Depalletizing Operation Optimization  

---

## 1. System Overview & Execution Architecture

The Repacking / Depalletizing Optimization Solver operates on a **discrete rolling-horizon** basis. At each triggering event (or fixed rescheduling interval), the Warehouse Management System (WMS) / Warehouse Control System (WCS) captures a snapshot of the current warehouse state at $t = 0$ and forecasts demand across the discrete planning horizon $\mathcal{T} = \{1, 2, \dots, T_{max}\}$.

### Data Flow Summary
1. **Inbound ($t = 0$ Snapshot):** The warehouse system transmits static physical constraints, item packaging master data, current Picking Reserve on-hand inventory, High Bay Reserve retrieval limits, and Picking Order (PIO) demand per time bucket to the solver.
2. **Pre-Processing & Validation:** The interface layer validates data integrity (e.g., integer layer divisibility) and pre-computes cumulative demand ($CO_{i,t}$) and unreplenished net stock ($NS_{i,t}^{pre}$).
3. **Optimization Execution:** The solver executes either the exact Mixed-Integer Linear Program (MILP) or a meta-heuristic (Genetic Algorithm / Simulated Annealing).
4. **Outbound (Actionable Schedule):** The solver returns time-bucketed control commands for station activation, High Bay pallet retrievals, partial pallet return Transport Orders (TPOs), tray induction schedules, and projected inventory/backlog KPIs.

---

## 2. Inbound Interface Requirements (Warehouse System $\rightarrow$ Solver)

### 2.1 Sets and Horizon Definition

| Symbol | Field Name | Data Type | Domain / Format | Description |
| :--- | :--- | :--- | :--- | :--- |
| $\mathcal{I}$ | `items` | `Array<String>` | Non-empty set of SKU IDs | Set of items (articles / SKUs) $i \in \mathcal{I}$ active in the current planning horizon. |
| $T_{max}$ | `t_max` | `Integer` | $T_{max} \in \mathbb{Z}_{>0}$ | Total number of discrete planning time buckets in $\mathcal{T} = \{1, 2, \dots, T_{max}\}$. |
| $T_{bucket}$ | `t_bucket_duration` | `Float` | $T_{bucket} > 0$ | Time duration of a single discrete time bucket (e.g., $15.0$ minutes). |

### 2.2 Static Infrastructure & Capacity Parameters
These parameters remain fixed across standard optimization runs unless physical warehouse configurations or shift policies change.

| Symbol | Field Name | Data Type | Domain / Constraint | Unit | Description |
| :--- | :--- | :--- | :--- | :--- | :--- |
| $S$ | `total_capacity_s` | `Integer` | $S \in \mathbb{Z}_{>0}$ | Cases / Trays | Total physical storage capacity of the Picking Reserve (each case is placed onto a separate tray). |
| $S_{lim}$ | `safety_limit_s_lim` | `Integer` | $0 < S_{lim} < S$ | Cases / Trays | Soft safety limit capacity of the Picking Reserve. |
| $A$ | `max_stations_a` | `Integer` | $A \in \mathbb{Z}_{>0}$ | Stations | Total number of physically available Repacking / Depalletizing Stations. |
| $Z_{\Delta}$ | `max_station_spread_z_delta` | `Integer` | $0 \le Z_{\Delta} \le A$ | Stations | Maximum allowable spread between the peak ($Z_{max}$) and minimum ($Z_{min}$) number of active stations across $\mathcal{T}$. |

### 2.3 SKU Packaging & Processing Master Data ($\forall i \in \mathcal{I}$)
Extracted from the WMS Item Master, Packaging Version (PKV), and Loading Unit (LU) Cubature data.

| Symbol | Field Name | Data Type | Domain / Constraint | Unit | Description |
| :--- | :--- | :--- | :--- | :--- | :--- |
| $L_i$ | `layer_proc_time_l` | `Float` | $L_i > 0$ | Minutes / Layer | Repacking / depalletizing time required to process a single layer of cases of item $i$ (must use the same time unit as $T_{bucket}$). |
| $CPP_i$ | `cases_per_pallet_cpp` | `Integer` | $CPP_i \in \mathbb{Z}_{>0}$ | Cases / Pallet | Number of cases on a full source pallet Loading Unit (LU) for item $i$. |
| $CPL_i$ | `cases_per_layer_cpl` | `Integer` | $CPL_i \in \mathbb{Z}_{>0}$ | Cases / Layer | Number of cases in a single layer on a pallet LU for item $i$ (batch quantity depalletized in one step). |
| $LPP_i$ | `layers_per_pallet_lpp` | `Integer` | $LPP_i = \frac{CPP_i}{CPL_i} \in \mathbb{Z}_{>0}$ | Layers / Pallet | Derived or explicit number of layers on a full pallet LU for item $i$. |

### 2.4 Dynamic Operational State & Demand Parameters ($\forall i \in \mathcal{I}, \forall t \in \mathcal{T}$)
Queried dynamically from the WMS/WCS at the start of every optimization run ($t = 0$).

| Symbol | Field Name | Data Type | Domain / Constraint | Unit | Description |
| :--- | :--- | :--- | :--- | :--- | :--- |
| $I_{i,0}$ | `initial_inventory_i0` | `Integer` | $I_{i,0} \in \mathbb{Z}_{\ge 0}$ | Cases | Initial On-Hand Inventory of item $i$ available in the Picking Reserve at $t = 0$. |
| $O_{i,t}$ | `pio_demand_o` | `Integer` | $O_{i,t} \in \mathbb{Z}_{\ge 0}$ | Cases | Picking Order (PIO) Demand of item $i$ required for picking by its staging deadline at the end of time bucket $t \in \mathcal{T}$. |
| $K_i$ | `max_pallets_per_bucket_k` | `Integer` | $K_i \in \mathbb{Z}_{\ge 0}$ | Pallets / Bucket | Maximum number of source pallet LUs of item $i$ that can be retrieved/processed in a single time bucket (bounded by High Bay source pallet availability and aisle transport limits). |

### 2.5 Pre-Computed Interface Parameters ($\forall i \in \mathcal{I}, \forall t \in \mathcal{T}$)
Computed automatically by the solver adapter upon receiving $I_{i,0}$ and $O_{i,t}$:
* **Cumulative Picking Order Demand ($CO_{i,t}$):**
  $$CO_{i,t} = \sum_{\tau=1}^{t} O_{i,\tau}$$
* **Pre-Replenishment Net Stock ($NS_{i,t}^{pre}$):**
  $$NS_{i,t}^{pre} = I_{i,0} - CO_{i,t}$$

### 2.6 Solver Policy & Objective Weight Configuration

| Symbol | Field Name | Data Type | Domain / Constraint | Description |
| :--- | :--- | :--- | :--- | :--- |
| $w_1, w_2, w_3, w_4$ | `objective_weights` | `Array<Float>[4]` | $w_k \ge 0, \sum_{k=1}^{4} w_k = 1$ | Normalized weights balancing: ($w_1$) storage utilization, ($w_2$) PIO backlog, ($w_3$) active stations, and ($w_4$) partial pallet returns. |
| $\alpha_1$ | `alpha_1_normal_penalty` | `Float` | $0 < \alpha_1 < \alpha_2$ | Marginal slope penalty for normal Picking Reserve utilization $\theta_t^{(1)} \in [0, S_{lim}]$. |
| $\alpha_2$ | `alpha_2_safety_penalty` | `Float` | $\alpha_2 > \alpha_1 > 0$ | Steep marginal slope penalty for safety buffer utilization $\theta_t^{(2)} \in [S_{lim}, S]$. |
| — | `strict_deadline_mode` | `Boolean` | `true` or `false` | If `true`, enforces hard deadline constraint $\Delta_{i,t} = 0$ ($\forall i \in \mathcal{I}, \forall t \in \mathcal{T}$). |

---

## 3. Outbound Interface Requirements (Solver $\rightarrow$ Warehouse System)

### 3.1 Repacking / Depalletizing Station Control ($\forall t \in \mathcal{T}$)
Consumed by Workforce Management / Robot Fleet Controller to activate or staff stations.

| Symbol | Field Name | Data Type | Domain | Unit | Description |
| :--- | :--- | :--- | :--- | :--- | :--- |
| $Z_t$ | `active_stations_z` | `Integer` | $\{0, 1, \dots, A\}$ | Stations | Number of active Repacking / Depalletizing Stations during time bucket $t$. |
| $Z_{min}$ | `min_active_stations` | `Integer` | $\{0, 1, \dots, A\}$ | Stations | Minimum number of active stations across the planning horizon $\mathcal{T}$. |
| $Z_{max}$ | `max_active_stations` | `Integer` | $\{0, 1, \dots, A\}$ | Stations | Peak number of active stations across the planning horizon $\mathcal{T}$. |

### 3.2 High Bay Reserve Retrieval & Transport Control ($\forall i \in \mathcal{I}, \forall t \in \mathcal{T}$)
Consumed by the High Bay Warehouse Control System (WCS) to schedule pallet pulls and return Transport Orders (TPOs).

| Symbol | Field Name | Data Type | Domain | Unit | Description |
| :--- | :--- | :--- | :--- | :--- | :--- |
| $P_{i,t}^{full}$ | `full_pallets_p_full` | `Integer` | $\mathbb{Z}_{\ge 0}$ | Pallets | Number of full pallet LUs of item $i$ completely depalletized during time bucket $t$. |
| $P_{i,t}^{part}$ | `partial_pallets_p_part` | `Integer` | $\mathbb{Z}_{\ge 0}$ | Pallets | Number of pallet LUs of item $i$ partially depalletized in bucket $t$ that require a return Transport Order (TPO) back to the High Bay Reserve. |
| $P_{i,t}^{full} + P_{i,t}^{part}$ | `total_pallets_retrieved` | `Integer` | $\le K_i$ | Pallets | Total source pallet LUs of item $i$ retrieved and processed in bucket $t$. |

### 3.3 Station Layer Schedule & Work-in-Progress ($\forall i \in \mathcal{I}, \forall t \in \mathcal{T}$)
Consumed by Repacking Station Controllers to govern batch depalletizing and inter-bucket work splitting.

| Symbol | Field Name | Data Type | Domain | Unit | Description |
| :--- | :--- | :--- | :--- | :--- | :--- |
| $N_{i,t}$ | `completed_layers_n` | `Integer` | $\mathbb{Z}_{\ge 0}$ | Layers | Total number of layers of item $i$ repacked onto trays and completed during time bucket $t$. |
| $N_{i,t}^{part}$ | `partial_pallet_layers_n_part` | `Integer` | $\mathbb{Z}_{\ge 0}$ | Layers | Exact number of layers of item $i$ depalletized from partially processed pallet LUs during bucket $t$. |
| $R_{i,t}$ | `replenished_cases_r` | `Integer` | $\mathbb{Z}_{\ge 0}$ | Cases / Trays | Quantity of item $i$ (in cases) inducted into the Picking Reserve during bucket $t$ ($R_{i,t} = CPL_i \cdot N_{i,t}$). |
| $CR_{i,t}$ | `cumulative_cases_cr` | `Integer` | $\mathbb{Z}_{\ge 0}$ | Cases / Trays | Cumulative cases of item $i$ added to the Picking Reserve up to the end of bucket $t$. |
| $W_{i,t}$ | `effective_workload_w` | `Float` | $\mathbb{R}_{\ge 0}$ | Layer-Equiv. | Effective workload (in layer-equivalents) processed by stations on item $i$ during bucket $t$ (supports work splitting across consecutive buckets $t-1$ and $t$). |
| $CW_{i,t}$ | `cumulative_workload_cw` | `Float` | $\mathbb{R}_{\ge 0}$ | Layer-Equiv. | Cumulative workload processed on item $i$ up to the end of bucket $t$. |

### 3.4 Picking Reserve Inventory & Order Fulfillment Projections ($\forall i \in \mathcal{I}, \forall t \in \mathcal{T}$)
Consumed by the WMS Dashboard for capacity monitoring and staging deadline alerts.

| Symbol | Field Name | Data Type | Domain | Unit | Description |
| :--- | :--- | :--- | :--- | :--- | :--- |
| $I_{i,t}$ | `on_hand_inventory_i` | `Float` | $\mathbb{R}_{\ge 0}$ | Cases / Trays | Projected physical stock of item $i$ remaining in the Picking Reserve at the end of bucket $t$. |
| $\Delta_{i,t}$ | `backlog_delta` | `Float` | $\mathbb{R}_{\ge 0}$ | Cases | Projected cumulative Picking Order (PIO) demand of item $i$ that missed its staging deadline at bucket $t$. |
| $NS_{i,t}$ | `net_stock_ns` | `Float` | $\mathbb{R}$ | Cases | Net Inventory Balance ($I_{i,t} - \Delta_{i,t} = NS_{i,t}^{pre} + CR_{i,t}$) at the end of bucket $t$. |
| $\theta_t^{(1)}$ | `normal_utilization_theta1` | `Float` | $[0, S_{lim}]$ | Cases / Trays | Aggregate Picking Reserve inventory within normal capacity limits at the end of bucket $t$. |
| $\theta_t^{(2)}$ | `excess_utilization_theta2` | `Float` | $[0, S - S_{lim}]$ | Cases / Trays | Aggregate Picking Reserve inventory exceeding soft safety limit $S_{lim}$ at the end of bucket $t$. |

---

## 4. Interface Validation & Pre-Flight Checks

Before invoking the optimization solver, the interface layer must enforce the following validation rules and return an error code if any check fails:

1. **Layer Divisibility Check:** For every item $i \in \mathcal{I}$, $CPP_i \pmod{CPL_i} = 0$ and $LPP_i = \frac{CPP_i}{CPL_i} \ge 1$. If $LPP_i = 1$, partial pallet variables $P_{i,t}^{part}$ and $N_{i,t}^{part}$ must be fixed to $0$ (as $LPP_i - 1 = 0$ in Constraint 3).
2. **Capacity Consistency Check:** $0 < S_{lim} < S$ and $\sum_{i \in \mathcal{I}} I_{i,0} \le S$.
3. **Weight Normalization Check:** $w_k \ge 0$ for $k \in \{1, 2, 3, 4\}$ and $\left|\sum_{k=1}^{4} w_k - 1.0\right| \le 10^{-6}$.
4. **Convex Piecewise Penalty Check:** $0 < \alpha_1 < \alpha_2$ (strictly required so the solver fills $\theta_t^{(1)}$ before $\theta_t^{(2)}$ without requiring binary segment-selection variables).
5. **Strict Deadline Feasibility Check (if `strict_deadline_mode == true`):** Verify that maximum theoretical replenishment capacity can satisfy demand, i.e., for each $i \in \mathcal{I}$ and $t \in \mathcal{T}$:
   $$I_{i,0} + t \cdot K_i \cdot CPP_i \ge CO_{i,t}$$

---

## 5. JSON Payload Schema Examples

### 5.1 Inbound Request Payload (`POST /api/v1/repacking/optimize`)

```json
{
  "run_metadata": {
    "run_id": "OPT-2026-11-18T08:00:00Z",
    "solver_strategy": "MILP",
    "time_limit_seconds": 60
  },
  "horizon": {
    "t_max": 4,
    "t_bucket_duration": 15.0
  },
  "warehouse_config": {
    "total_capacity_s": 150,
    "safety_limit_s_lim": 100,
    "max_stations_a": 4,
    "max_station_spread_z_delta": 1
  },
  "policy": {
    "objective_weights": [0.05, 0.65, 0.15, 0.15],
    "alpha_1_normal_penalty": 0.1,
    "alpha_2_safety_penalty": 5.0,
    "strict_deadline_mode": false
  },
  "items": {
    "SKU_A": {
      "layer_proc_time_l": 2.5,
      "max_pallets_per_bucket_k": 2,
      "cases_per_pallet_cpp": 40,
      "cases_per_layer_cpl": 8,
      "initial_inventory_i0": 16,
      "pio_demand_o": { "1": 8, "2": 24, "3": 16, "4": 24 }
    },
    "SKU_B": {
      "layer_proc_time_l": 3.0,
      "max_pallets_per_bucket_k": 2,
      "cases_per_pallet_cpp": 36,
      "cases_per_layer_cpl": 6,
      "initial_inventory_i0": 12,
      "pio_demand_o": { "1": 12, "2": 18, "3": 24, "4": 18 }
    }
  }
}
```

### 5.2 Outbound Response Payload (`200 OK`)

```json
{
  "run_metadata": {
    "run_id": "OPT-2026-11-18T08:00:00Z",
    "status": "OPTIMAL",
    "objective_value_j": 1.54,
    "solve_time_seconds": 0.08
  },
  "station_schedule": {
    "min_active_stations": 2,
    "max_active_stations": 2,
    "active_stations_z": { "1": 2, "2": 2, "3": 2, "4": 2 }
  },
  "reserve_utilization": {
    "normal_utilization_theta1": { "1": 24.0, "2": 18.0, "3": 18.0, "4": 16.0 },
    "excess_utilization_theta2": { "1": 0.0, "2": 0.0, "3": 0.0, "4": 0.0 }
  },
  "item_schedules": {
    "SKU_A": {
      "completed_layers_n": { "1": 1, "2": 3, "3": 2, "4": 3 },
      "replenished_cases_r": { "1": 8, "2": 24, "3": 16, "4": 24 },
      "full_pallets_p_full": { "1": 0, "2": 0, "3": 0, "4": 0 },
      "partial_pallets_p_part": { "1": 1, "2": 1, "3": 1, "4": 1 },
      "partial_pallet_layers_n_part": { "1": 1, "2": 3, "3": 2, "4": 3 },
      "effective_workload_w": { "1": 1.0, "2": 3.0, "3": 2.0, "4": 3.0 },
      "on_hand_inventory_i": { "1": 16.0, "2": 16.0, "3": 16.0, "4": 16.0 },
      "backlog_delta": { "1": 0.0, "2": 0.0, "3": 0.0, "4": 0.0 }
    },
    "SKU_B": {
      "completed_layers_n": { "1": 1, "2": 2, "3": 4, "4": 3 },
      "replenished_cases_r": { "1": 6, "2": 12, "3": 24, "4": 18 },
      "full_pallets_p_full": { "1": 0, "2": 0, "3": 0, "4": 0 },
      "partial_pallets_p_part": { "1": 1, "2": 1, "3": 1, "4": 1 },
      "partial_pallet_layers_n_part": { "1": 1, "2": 2, "3": 4, "4": 3 },
      "effective_workload_w": { "1": 1.0, "2": 2.0, "3": 4.0, "4": 3.0 },
      "on_hand_inventory_i": { "1": 6.0, "2": 0.0, "3": 0.0, "4": 0.0 },
      "backlog_delta": { "1": 0.0, "2": 0.0, "3": 0.0, "4": 0.0 }
    }
  }
}
```