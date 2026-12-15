# Elucis AI user guide

How to use each page of Elucis AI. Under each heading, explain in your own words: what the page is for, what you can do on it, and one tip. Add a screenshot where it helps.

## Getting started
he Getting Started section helps users access Elucis AI and organize their work.

Sign in to your account using the available login process.

Create a workspace to organize your product research and customer feedback.

Switch between workspaces when working with different projects or teams.

Tip: Select the correct workspace before importing data to keep project information organized.

## Imports
 The Imports section allows users to bring customer feedback and other relevant information into Elucis AI.

Upload supported data files such as CSV, JSON, JSON Lines, and text files.

Review the suggested column mappings to identify the fields containing customer information.

Check the import report to understand the import results and identify any issues.

Tip: Ensure that your file contains properly organized columns and valid data before importing.

To import product metrics, choose **Product metrics** as the type and upload a CSV with a
metric name, a date and a value on each row, plus an optional dimension such as the product
area. If some rows repeat values already stored for the same metric, date and dimension, the
page asks whether to **replace** or **keep** the stored values; to cancel, leave the page.
The import report shows received = imported + rejected + kept.

## Metrics

Metrics shows each imported product metric over time, one line per dimension, on one scale
from zero. A value that is missing for a date stays missing: the line breaks there and the
table view says "No data"; nothing is estimated. Releases appear as dashed markers at their
dates. Editors and Owners register a release (version, date, optional notes) in the Releases
panel; Viewers can read everything.
## Dashboard
 The Dashboard provides an overview of the analysis pipeline and helps users understand the progress of their data processing.

Review the different pipeline steps to understand the analysis workflow.

Monitor the progress of the data processing stages.

Run an analysis to process imported customer feedback and generate useful results.

Tip: Make sure your data has been imported successfully before running an analysis.
## Insights
The Insights section presents important findings identified from customer feedback.

Read the headline to understand the main finding from the analysis.

Review the statistics row for a summary of relevant analysis information.

Open individual themes to explore detailed findings and their supporting customer quotes.

**Feedback and usage** lists every priority item with a linked metric, with its usage trend and any disagreement between feedback and usage. Without imported metrics it says that no behaviour data exists.

Tip: Always examine the supporting customer quotes to understand the context behind an insight. 

## Themes
The Themes section organizes related customer feedback into meaningful topics.

Search for specific themes to find relevant customer feedback.

Sort themes to explore them in a more organized way.

Open a theme to understand its details and the feedback associated with it.

Tip: Compare related themes to identify recurring customer problems and product improvement opportunities.



## Requests
The Requests section organizes customer requests into groups based on related needs or topics.

Explore request groups to understand common customer requirements.

Open a request group to view its detailed information.

Review the information available in the detail view to understand the requests and their context.

Tip: Look for frequently repeated requests because they may indicate important customer needs.

## Review
The Review section allows users to check and improve the labels assigned by the AI system.

Examine the labels suggested by the AI.

Accept labels that correctly represent the customer feedback.

Correct labels when the suggested classification is inaccurate.

Tip: Review the original feedback carefully before accepting or correcting an AI-generated label.

## Priorities
The Priorities section helps users evaluate and organize product requests based on their importance.

Review the RICE score to understand how requests are evaluated.

RICE represents Reach, Impact, Confidence, and Effort.

Set the effort required to implement a particular request.

The workspace Owner chooses the scoring framework with **Change framework** at the top of the page:
- **RICE**, the default.
- **ICE**: Impact × Confidence × Ease, each scored 1 to 10.
- **Value vs Effort**: Reach × Impact ÷ Effort.
- **Weighted scoring**: you set a weight from 0 to 10 for Reach, Impact, Confidence and Ease.

Every framework uses the same evidence inputs, and Ease comes from your effort estimate. Each score shows its formula worked out. Every change is recorded in the audit log. Editors and Viewers can see which framework is in use.

**Usage metrics.** Once product metrics are imported, Editors and Owners can open an item and choose **Link a metric**. Pick the metric, the dimension (for example the Login area) and whether the metric should move with demand (usage) or against it (for example a drop-off rate). The item then shows the metric's recent values as a small trend, its latest value, its direction and its share of all dimensions. A missing value leaves a gap in the trend.

When feedback and the linked metric disagree, the item shows both signals and does not choose between them. This happens when feedback is rising, or the item is in the top quarter, while the metric moves the other way, or when a top request group's area holds under 5% of usage. The disagreement also lowers Confidence one level, and the reason is shown.

**Usage reach (optional, off by default).** In **Change framework**, an Owner can choose a metric under **Usage reach**. Items linked to that metric then take its latest value as Reach, marked "From a linked usage metric". Items without a link keep counting records, a different unit, and say so.

Use the prioritization information to compare product opportunities.

Tip: Consider both customer impact and implementation effort when deciding which requests deserve attention.
## PRDs
The PRDs section helps users create Product Requirements Documents based on identified customer insights and priorities.

Generate a PRD using the available product information.

Read the generated document and review its requirements.

Edit the content to improve clarity and accuracy.

Write user stories for a PRD: each story says who wants what and why, cites the customer records behind it, and has Given/When/Then acceptance criteria. On the Requests page, "PRD with user stories" writes both at once. Stories are edited with the PRD and included in the export.

Export the PRD for further use and sharing.

Tip: Always review and refine an AI-generated PRD before sharing it with your development team.
## Roadmap
The Roadmap section helps users organize planned product improvements according to their development timeline.

The roadmap contains three main lanes:

Now: Items that are currently being addressed or are planned for immediate attention.

Next: Items intended for upcoming development.

Later: Items planned for a future stage.

Users can move items between the lanes to reflect changes in product priorities.

Tip: Keep the roadmap updated as priorities and development plans change.

## Assistant
The Assistant provides an interactive way to explore information and ask questions about customer feedback and product insights.

Ask questions about imported data, customer feedback, and identified themes.

Explore insights and request relevant information.

Review citations to understand which evidence supports the assistant's responses.

Use the supporting evidence to verify the information provided.

When the assistant displays "Not enough evidence", it means the available information does not provide sufficient support for a reliable answer.

Tip: Ask specific questions and check the citations before using an answer to make product decisions

## Settings
The Settings section allows users to manage workspace-related information and configuration.

View and manage workspace members.

Review member roles and their associated access permissions.

Explore the available privacy settings.

Manage workspace-related configurations according to your access level.

Tip: Review workspace membership and privacy settings regularly to maintain appropriate access to project information.

