# Automated Translation Pipeline for Scholarly Books in the Humanities, Social Sciences, and Theology

English · [한국어](README.md)

This is a Claude pipeline for translating foreign-language scholarly books. It translates books written in the Latin alphabet, such as English, German, and French, **into Korean**. It is meant only for producing aids for personal reading and reference, so it keeps the translation as literal as possible. If you connect Google Drive, every stage runs automatically.

## What you need

- A paid Claude plan (Pro or higher; Max recommended). The skill draws on your own usage limits. A whole book uses a lot of them, so on Pro it takes anywhere from several days to a few weeks.
- Code execution and file creation turned on in Claude's settings.
- A PDF of the book. A file with selectable text works best, but scans work too.
- Cloud storage is optional, but Google Drive must be connected for the translation to run automatically.

## Installation

1. Download [`book-translation-pipeline.zip`](https://github.com/arkiious/Jeronimo/raw/main/download/book-translation-pipeline.zip). Do not unzip it.
2. In Claude, go to Customize > Skills, click +, and choose Upload a skill. If you only see Plugins, go to Plugins > Add > Upload plugin.

In Claude Code, you can also do this:

```
/plugin marketplace add arkiious/Jeronimo
/plugin install book-translation-pipeline@book-translation
```

## Translating a book

> 이 책 번역하자. ("Let's translate this book.")

Claude first measures the book and estimates how long it will take. It then asks where to keep the working files.

| Location | How work continues | When it fits |
|---|---|---|
| A folder on your computer | Automatically, while the computer is on | You use the Claude desktop app or Claude Code |
| Google Drive | Automatically, even with the computer off | You have connected Google Drive to Claude |
| A resume file | Each time you upload the file to a new chat | You have neither of the above |

The resume file is a single zip containing all the work done so far. If the chat ends or you hit a limit, upload that file and the book's PDF to a new chat and say "이어서 번역해 줘" ("Continue the translation"). You only need to keep the most recent one.

### Schedule

By default the scheduled task runs every 5 hours around the clock, matching the cycle of Claude's 5-hour usage limit. The interval carries straight on across midnight: each run moves the next one to 5 hours later, so the times of day shift from one day to the next. If your usage limit runs short, the interval stays the same and each run translates less. Some runs may therefore translate nothing and simply wait.

To change this, say so when you start the book. You can also change it partway through.

> 8시간 간격으로 해 줘. ("Run it every 8 hours.")

> 쉬지 않고 이어서 해 줘. ("Keep going without a break.")

Working without a break finishes sooner, but the book will use up nearly all of your limit in the meantime. If the working folder is on your own computer, the computer has to be on. With a resume file, nothing runs on a schedule.

## The full process

### Preparation

#### 1\. Estimate

The pipeline starts with an estimate. It measures the length of the whole book, then uses the amount of footnotes, quotations, and other languages to pick one easy, one average, and one difficult passage. It reads these to see how dense the argument is, that is, how far the meaning of what follows would go astray if one sentence were missed. From this it estimates how many days the translation will take, how many pages to translate at a time, and how many rounds of review to run. The harder the book, the smaller the portions and the more rounds of review.

#### 2\. Review of the original

It reads the preface, the conclusion, and the opening and close of each chapter, and looks into reviews and related research. It then sets out whom the author is arguing against and what the author claims, where the author departs from the prevailing scholarly view, and which passages are easy to mistranslate.

#### 3\. Full read-through

It reads the original from beginning to end and writes down in advance what only someone who has read the whole book can know. For each portion it prepares a guide of about five lines, covering such things as what the passage does in the argument of the book as a whole, whose views it reports, and whether the author agrees with them. It also collects expressions whose meaning becomes clear only later in the book and shows them to the translator of each portion where they appear.

#### 4\. Terminology research

It picks 20–50 concepts that carry the author's argument and gathers how the author uses each of them across the whole book. It also looks up how they are rendered in Korean scholarship and existing Korean translations. On this basis it settles the terms in advance and builds a glossary. Where it revises an existing rendering or coins a new one, it explains why in a translator's note.

#### 5\. Trial translation

It translates the first three portions of the book. Two reviewers check the same draft separately, and another agent compares their results to see who missed what. This fixes the portion size and the number of review rounds. You only need to answer a few questions at the start. If the working folder is in a connected cloud service or on your own computer, scheduled tasks carry the work on by themselves over several days from here.

### Translation

#### 6\. First draft

The translator begins by reading the translation guidelines, the glossary, the results of the review of the original, summaries of the preceding parts, and the guide for the portion at hand. Before translating, it identifies whom the author is arguing against and what the author claims in this passage, and what background the author left unexplained on the assumption that any specialist would know it. After translating, it sets the original aside and reads only the Korean, fixing sentences where a reference is unclear or where someone else's view reads as the author's own. It notes the places it was unsure of and the facts it could not confirm, and passes them to the reviewer.

#### 7\. Translation review

A new agent reviews the draft. It first reads only the translation and summarizes what the author claims and what the author rejects. It then summarizes the original in the same way and compares the two. Where they disagree, it finds the cause and corrects it. Next it sets the original and the translation side by side and checks them sentence by sentence, looking for omissions and for cautious conjectures that have turned into assertions. It decides the translator's uncertain passages afresh from the original and looks up the unconfirmed facts itself.

### Editing

#### 8\. First edit

Once a chapter is complete, an editor agent reads the whole chapter straight through, as a reader would. It checks whether the opening claim carries through to the end, whether the same concept is rendered the same way throughout, whether two concepts the author distinguishes have been merged into one Korean word, and whether the author's voice comes through. When something seems off, it checks the original before making a change. If an error keeps recurring, it adds a rule to the guidelines to prevent it from the next chapter on.

#### 9\. Second edit

The first edit consults the original only where something seems off. The second edit, done after the whole book has been translated, checks every paragraph against the original again with the finished guidelines and glossary in hand. It looks for four things in particular: whether a view the author merely reports has become the author's own claim; whether two names for one thing read as two different things; whether a conjecture has become an assertion, or "not all are" has become "none are"; and whether who did what to whom has been reversed.

#### 10\. Copyediting

A new copyeditor, who does not see the original, reads only the Korean. It finds sentences that would trip up a reader, because they sound translated or do not hold together, and suggests better wording. Since polishing the Korean alone can shift the meaning, the editor who did the second edit checks each suggestion against the original and decides whether to accept it.

#### 11\. Proofreading

When work on the sentences is done, a proofreader goes over the whole book. It corrects spelling, spacing, and the transcription of foreign words, and makes names and book titles consistent. Where a cited book has a published Korean translation, it adds that edition to the bibliography. Finally, it checks the whole book against the original for missing paragraphs, notes, or figures.

### Final stage

#### 12\. Final quality check

Part of the finished manuscript is given to a new agent, which judges the final quality of the translation. The sample covers about 50,000 characters of the original, combining passages that were hard to translate with others chosen at random, and is checked against the original. Six errors corrected earlier are deliberately put back into the sample to see how many of them the agent finds. If even one error that changes the meaning turns up, it is corrected, that chapter is reviewed again, and a fresh sample is judged. If errors still turn up the third time, the manuscript does not pass, and you are told which chapters to read with care.

#### 13\. Producing the book

The finished manuscript is made into a single PDF with figures, footnotes, translator's notes, and a bibliography. The original page numbers are marked in the text, so you can go straight to the original whenever you want to check something. Along with the PDF, you receive the result of the final quality check and a list of passages that need a specialist's eye.

#### 14\. Wrap-up

When the translation is finished, the pipeline works out which errors kept recurring in this book and feeds that into the guidelines for the next one. New rules are tested first, and only those that actually reduce errors are kept. The terms settled for this book are also saved for reuse in other books in the same field. You receive the improved skill as a new file; reinstall it and it applies from your next book.

**Passing through every stage of this process does not mean the translation is free of mistranslations. Always check the original before you cite it!!**

## Copyright

This repository shares a tool, not translations. If a book is still under copyright, use the translation only for your own reading, and do not share the file or post it online. Publishing a translation requires separate translation rights.

## Feedback

Ideas for improving the process and the quality of the translation are welcome. Please post them in this repository's Issues.

Please also tell us where you got stuck during installation or which instructions were hard to follow.

## License

MIT. You are free to use, modify, and share it. Rights in any translation you produce follow the copyright of the original book.
