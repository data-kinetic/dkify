# Close checklist — {{PERIOD}}

> Built by `/cf-close`. Tick each item before the period is signed off.

- [ ] All operating accounts linked and synced (`/cf-sync` clean this period)
- [ ] Balance tie-out passes — {{TIE_OUT}}
- [ ] Closing cash {{CLOSING}} matches the bank statement closing balance
- [ ] {{N_TXN}} transactions reviewed; none left as `pending` that should have settled
- [ ] Every category total looks reasonable vs prior month (no misclassifications)
- [ ] Unexplained deposits from `/cf-reconcile` classified (revenue / financing / other)
- [ ] Possible duplicate charges from `/cf-spend` confirmed or disputed
- [ ] Reconciliation decisions logged in `.dk/packs/cf/memory/decisions.md`
- [ ] Report committed under `outputs/month-end/{{PERIOD}}/`
