import type { AdmissionBudget, PreAdmissionPlan } from "../types";

/**
 * The gateway's `calculate_budget` (services/gateway/pre_admission.py), repeated here so the
 * sliders update without a request. Change both together: tests/test_pre_admission.py runs the
 * two on the same random inputs and fails if any figure differs.
 */

const NEAR_LIMIT_PERCENT = 90;

export interface BudgetInputs {
  days: number;
  room_rate: number | null;
  total_bill: number | null;
  room_cap: number | null;
  sum_insured: number | null;
  payout_limit: number | null;
  has_proportionate_clause: boolean;
  copay_percent: number;
  associated_fee_percent: number;
}

/** Python's round(): halves go to the even neighbour. */
function round(value: number): number {
  const floor = Math.floor(value);
  const rest = value - floor;
  if (rest !== 0.5) return rest > 0.5 ? floor + 1 : floor;
  return floor % 2 === 0 ? floor : floor + 1;
}

export function calculateBudget(input: BudgetInputs): AdmissionBudget {
  const { days, room_cap: cap, payout_limit: payoutLimit, sum_insured: sumInsured } = input;
  const rate = input.room_rate ?? 0;
  const roomTotal = rate * days;
  const total = Math.max(input.total_bill ?? 0, roomTotal);
  const associated = round(((total - roomTotal) * input.associated_fee_percent) / 100);

  const excessPerDay = cap === null ? 0 : Math.max(0, rate - cap);
  const roomExcess = excessPerDay * days;
  const applies = input.has_proportionate_clause && excessPerDay > 0;
  const feeCut = applies ? round(associated * (excessPerDay / rate)) : 0;

  const admissible = total - roomExcess - feeCut;
  const copay = round((admissible * input.copay_percent) / 100);
  const afterCopay = admissible - copay;
  const payout = payoutLimit === null ? afterCopay : Math.min(afterCopay, payoutLimit);

  const roomUse = cap && rate ? rate / cap : null;
  const billUse = payoutLimit && total ? total / payoutLimit : null;
  // A limit of zero means the policy excludes this treatment altogether.
  const excluded = payoutLimit === 0;
  const usage =
    excluded || (roomUse === null && billUse === null)
      ? null
      : Math.max(roomUse ?? 0, billUse ?? 0);

  return {
    total_bill: total,
    room_total: roomTotal,
    safe_room_total: cap === null ? null : cap * days,
    excess_room_per_day: excessPerDay,
    room_excess_total: roomExcess,
    proportionate_deduction_applies: applies,
    deduction_percent: applies ? round((excessPerDay / rate) * 1000) / 10 : 0,
    associated_fees: associated,
    associated_fee_deduction: feeCut,
    copay_amount: copay,
    over_payout_limit: afterCopay - payout,
    estimated_insurer_payout: payout,
    estimated_out_of_pocket: total - payout,
    policy_year_margin: sumInsured === null ? null : Math.max(0, sumInsured - payout),
    usage_percent: usage === null ? null : round(usage * 100),
    margin_driver: usage === null ? null : roomUse === usage ? "ROOM" : "BILL",
    margin_status: excluded
      ? "OVER_LIMIT"
      : usage === null
        ? null
        : usage > 1
        ? "OVER_LIMIT"
        : usage * 100 >= NEAR_LIMIT_PERCENT
        ? "NEAR_LIMIT"
        : "WITHIN_LIMIT",
  };
}

/** The co-pay the policy applies to everyone. Age-based ones are left for the user to add. */
export function defaultCopay(plan: PreAdmissionPlan): number {
  return plan.policy_copay_min_age === null ? plan.policy_copay_percent ?? 0 : 0;
}
