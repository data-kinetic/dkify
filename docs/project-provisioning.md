# Bottom-up project provisioning

`dkify project provision` creates a private empty GitHub repository through Carbon, bootstraps it locally, pushes the attributed first commit, and then lets Carbon connect the repository, create the project, apply topics, select its default execution profile, and enroll it in the mesh.

```yaml
schema: dk.project.provision.v1
project:
  name: payments-api
repository:
  create: data-kinetic/payments-api
  into: /absolute/path/payments-api
  topics: [dk-managed, payments]
dkify:
  profile: full
  agents: [goose, codex]
meshTag: dk
defaultExecutionProfile: standard-goose
```

Run `dkify project provision payments-api --manifest provision.yaml`. If a selected-repositories GitHub App installation cannot yet see the new repository, the command returns its installation settings URL. Grant access, then run `dkify project resume <operation-id>`. Local state is retained under `~/.dk/provisions/`; retries continue an attributed checkout and never delete the GitHub repository.

Direct hosted dispatch can override the project default with `dkify runs submit … --execution-profile <uuid>`. Local execution remains explicit and does not consume hosted execution profiles.
