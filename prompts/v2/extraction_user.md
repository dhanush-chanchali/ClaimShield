Extract structured `BillLineItem` records from the untrusted hospital bill below.

<UNTRUSTED_BILL_DATA>
{bill_text}
</UNTRUSTED_BILL_DATA>

Return strict JSON array matching `BillLineItem` fields (`line_no`, `description`, `category`, `amount_inr`, `quantity`, `unit_price_inr`, `timestamp`, `lab_order_id`, `invoice_no`).
