# How we protect customer data

## Personal details are masked first
Before any AI step, names, emails, phone numbers and other personal details are replaced. If masking fails, the record is not analysed at all.

## AI runs locally
The AI models run on your own machine through Ollama. Customer feedback is not sent to a cloud AI service.

## Cloud backup is off by default
An optional cloud AI backup exists, but it is off unless a workspace Owner turns it on, and it only ever receives masked text.

## Workspaces are separated
Each workspace's data is isolated in the database, so one workspace can never see another's feedback.

## Product names can be allowed
An Owner can list the product's own names so they are not masked by mistake. Everything else stays masked.

## Questions or concerns
See our [security policy](../SECURITY.md) for how to report a problem privately.
