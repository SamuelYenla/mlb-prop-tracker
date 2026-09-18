# The Playbook Guy — daily research pipeline

Deploys the scheduler and Lambda from the pipeline plan: EventBridge
Scheduler triggers a Lambda every morning, which pulls data, scores
picks, and writes them to S3. Distribution (Whop, a staging feed,
whatever comes next) is intentionally out of scope here — this module
only gets you a 6am run you can actually trust.

## Prerequisites

- Terraform >= 1.5
- AWS credentials with permission to create IAM roles, Lambda, S3,
  Secrets Manager, EventBridge Scheduler, SNS, and CloudWatch resources
- Your two API keys (Anthropic, sports data provider) ready to paste
  in — they never get committed anywhere

## Deploy

    cp terraform.tfvars.example terraform.tfvars
    # edit terraform.tfvars with your real alert_email

    terraform init
    terraform plan
    terraform apply

## After the first apply — set the real secret values

Terraform creates empty secret containers on purpose, so keys never
land in state or git history. Set the actual values once, here:

    aws secretsmanager put-secret-value \
      --secret-id "$(terraform output -raw anthropic_secret_name)" \
      --secret-string "sk-ant-..."

    aws secretsmanager put-secret-value \
      --secret-id "$(terraform output -raw sports_data_secret_name)" \
      --secret-string "your-data-api-key"

Rotating a key later is the same command, no redeploy needed — the
Lambda reads whatever is currently in the secret at invoke time.

## Confirm the email subscription

AWS emails `alert_email` a confirmation link right after `apply`.
Alerts won't deliver until that link is clicked.

## Data sources

`pull_slate_data` in `lambda_src/handler.py` pulls from two free, keyless sources:

- **MLB Stats API** (`statsapi.mlb.com`) — today's games, probable pitchers, active-roster hitters, season stats. No dependencies beyond `urllib`.
- **National Weather Service** (`api.weather.gov`) — an hourly forecast (temperature, wind speed, wind direction) for each game's venue, matched to first pitch. Official, well-documented, US-only. Skipped automatically for fixed-dome parks (no fetch attempted) and for Rogers Centre (Toronto is outside NWS coverage regardless of roof state).

`lambda_src/mlb_parks.py` is the static venue table backing both the roof-type logic above and HR park factor — coordinates and roof type for all 30 parks, but park factor is only filled in for the 4 values that came through the Venom Analytics data pasted into this conversation (Coors, Yankee Stadium, Great American, Oracle Park). The other 26 are `None` on purpose, not guessed — see the comment at the top of that file for where to pull current numbers from and why it's a once-a-season refresh, not a daily one. Two venues (Athletics, Rays) are flagged in that file as temporary homes worth double-checking are still current.

All of this has been checked against mocked responses shaped like each API's real (undocumented, for MLB Stats API and Savant; official, for NWS) output — including running the actual shipped `handler.py` against those mocks end-to-end — not against a live call. Worth a real `aws logs tail` check on the first live invoke.

**Statcast (Barrel%, Hard Hit%, xSLG, xBA, HR/FB) is still not wired up.** Baseball Savant has no official API at all — confirmed, not assumed. The one lead that looked promising (a "Rolling Windows" leaderboard) turned out to use a plate-appearance-based window, not the calendar-day rolling window Venom describes, and its data loads via JavaScript after the page renders, so there's no confirmed parameter scheme to call it directly. The reliable path is Baseball Savant's season-long Custom Leaderboard export (`/leaderboard/custom`, confirmed structure, CSV output) — trading "last 14 days" for "season-to-date." That's a real, deliberate scope decision, not an oversight, and it's not built yet pending that call.

## Fill in the actual logic

`score_picks` in `lambda_src/handler.py` is the one remaining `TODO` —
the actual scoring call. Until it's filled in, the Lambda pulls real
data successfully and then fails loudly at the scoring step, which is
at least an honest way to find out the alerting works.

## Test that alerts actually reach you

Don't wait on a daily-period alarm to discover a broken subscription —
test the delivery path directly:

    aws sns publish --topic-arn "$(terraform output -raw alerts_topic_arn)" --message "test alert, ignore"

That should land in your inbox within a minute or two. If it doesn't,
the confirmation link from the step above almost certainly wasn't
clicked yet.

To check the Lambda's actual failure path (the stubbed TODOs raising
`NotImplementedError`), invoke it directly and read the logs rather
than waiting on the alarm:

    aws lambda invoke --function-name "$(terraform output -raw lambda_function_name)" /tmp/out.json
    aws logs tail "/aws/lambda/$(terraform output -raw lambda_function_name)" --since 5m

The failure-destination config means that invocation should also
trigger an SNS alert within seconds — the two daily CloudWatch alarms
(`lambda-errors`, `zero-picks`) are the slower backstop, evaluated
once a day to match a once-a-day job, not something you should expect
to flip state within minutes of a manual test.

## Pause fast

One click: AWS Console → EventBridge → Scheduler → select
`<project>-daily-6am` → Disable. `update-schedule` via the CLI needs
the entire schedule definition resent (target, role, flexible time
window, all of it), so it isn't actually faster than the console for
a one-off pause.

For a change that should survive the next `apply`, set
`schedule_state = "DISABLED"` in `terraform.tfvars` and reapply —
`terraform plan` will show a single in-place attribute change, not a
resource recreation.

## Adding dependencies later

Once `handler.py` calls the Anthropic SDK or any other HTTP client,
note that the `archive_file` data source in `lambda.tf` only zips
`lambda_src/` as-is — it does not install anything. Either add a
Lambda Layer for the dependencies, or `pip install --target
lambda_src/ <package>` before `terraform apply`.

## Not included yet

- Remote state (S3 backend + DynamoDB lock table) — add before this
  is shared with anyone else or becomes production-critical
- Slack alerting — SNS-to-email works now; Slack needs either AWS
  Chatbot or a small forwarding Lambda subscribed to the same topic
- The actual data pull and Claude scoring call — that's the next piece
