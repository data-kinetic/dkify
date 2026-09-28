# Month-end close — {{PERIOD}}

**{{COMPANY}} · {{RANGE}} · confidential**

> Built by `/cf-close`. Opening/closing balances are reconstructed from current Plaid
> balances rolled backward over transaction movements. The tie-out below must pass.

## Balance summary

| | |
|---|---|
| Opening cash | {{OPENING}} |
| Inflows | {{INFLOW}} |
| Outflows | {{OUTFLOW}} |
| Net change | {{NET}} |
| Closing cash | {{CLOSING}} |
| Transactions | {{N_TXN}} |
| Tie-out (opening + net == closing) | {{TIE_OUT}} |

## Outflows by category

{{CAT_TABLE}}

## Notes

- Closing cash is across linked **depository** accounts. Link every operating account via
  `/cf-link` for a complete picture.
- Plaid returns point-in-time balances; opening/closing are derived, not statement-stamped.
  Tie to the bank statement before signing off (see the checklist).
