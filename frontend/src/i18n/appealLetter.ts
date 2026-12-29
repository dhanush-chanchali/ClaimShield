import type { AppealLetter, LanguageCode } from "../types";

type LetterText = Pick<AppealLetter, "language" | "subject" | "salutation" | "body">;

/**
 * Show the appeal letter in the chosen language without running the audit again.
 *
 * When `fallback_used` is true the gateway filled in a fixed template, so the same letter can be
 * filled in here. Keep the wording identical to `safe_fallback_appeal_draft` in
 * services/model_service/structured_output.py. A letter written by a model is returned as it is.
 */
export function letterIn(letter: AppealLetter, lang: LanguageCode): LetterText {
  if (lang === letter.language || !letter.fallback_used) return letter;

  const { bill_id: bill, policy_id: policy } = letter;
  const amount = letter.disputed_amount_inr.toLocaleString("en-US");
  const clauses = letter.cited_clauses.join(", ") || "applicable policy wording";

  const templates: Record<LanguageCode, Omit<LetterText, "language">> = {
    en: {
      subject: `Request for Claim Reconsideration — Policy ${policy} / Bill ${bill}`,
      salutation: "Dear Claims Grievance Officer,",
      body:
        `I respectfully request reconsideration of INR ${amount} deducted ` +
        `on hospital bill ${bill} under policy ${policy} (${clauses}). ` +
        "Please re-verify the itemized invoice and supporting medical records.",
    },
    te: {
      subject: `క్లెయిమ్ పునఃపరిశీలన అభ్యర్థన — పాలసీ ${policy} / బిల్లు ${bill}`,
      salutation: "గౌరవనీయ క్లెయిమ్స్ ఫిర్యాదు అధికారి గారికి,",
      body:
        `పాలసీ ${policy} క్రింద ఆసుపత్రి బిల్లు ${bill} పై తగ్గించిన రూ. ${amount} ` +
        `మొత్తాన్ని (${clauses}) దయచేసి పునఃపరిశీలించాలని అభ్యర్థిస్తున్నాను.`,
    },
    hi: {
      subject: `क्लेम पुनर्विचार अनुरोध — पॉलिसी ${policy} / बिल ${bill}`,
      salutation: "आदरणीय क्लेम शिकायत अधिकारी महोदय,",
      body:
        `पॉलिसी ${policy} के अंतर्गत अस्पताल बिल ${bill} पर काटी गई INR ${amount} ` +
        `राशि (${clauses}) का कृपया पुनर्विचार करने का अनुरोध है।`,
    },
  };
  return { language: lang, ...templates[lang] };
}
