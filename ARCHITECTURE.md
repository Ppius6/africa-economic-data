# Architecture

## Overview

This project collects economic and trade data for 54 African countries, turns it into tested tables, and lets anyone question it in plain language at [africadata.piusmutuma.com](https://africadata.piusmutuma.com). It has two parts:

- **A data pipeline** that loads, cleans and models the data.
- **A chat agent** that answers questions from the finished tables.

Everything runs in Docker on one computer.

## The data pipeline

### Sources

- **World Bank, World Development Indicators:** 26 measures such as GDP, inflation and population, from 1990.
- **UN Comtrade:** goods trade between countries from 1990, and by product group from 2000.

### Layers

| Layer | Where | Purpose |
|---|---|---|
| Raw | PostgreSQL | API responses stored unchanged as JSON |
| Staging | PostgreSQL | Cleaned, typed and consistently named data |
| Core | PostgreSQL | Matched trade flows, and the history of changed values |
| Marts | ClickHouse | Eleven finished tables for analysis and the chat |

dbt builds everything after the raw layer. Dagster runs three separate jobs: World Bank data, total trade, and trade by product. Each can run on a schedule or by hand.

### Main design decisions

- **Two databases:** PostgreSQL suits loading and history, while ClickHouse is fast at totals over millions of rows. The largest mart has about 6.2 million.
- **A live bridge:** ClickHouse reads the PostgreSQL tables directly when it builds the marts, so no separate copying step is needed.
- **Safe to run again:** each load replaces its own slice of data, so repeating it creates no duplicates.
- **History is kept:** when the World Bank revises a figure or reclassifies a country, the earlier version stays on record.
- **Both sides of each trade:** exporters and importers often report different values. Both are stored, and the importer's is preferred where it exists.
- **Late reporting:** the trade jobs reload the last five complete years on each run, because many countries report late.
- **Contracts and tests:** a mart fails to build if its columns do not match their declared types, and tests check that the trade tables agree with each other.

The [README](README.md#key-design-decisions) explains the trade decisions in more detail.

## The chat agent

1. The visitor's question reaches a FastAPI service, which applies the usage limits.
2. The AI model receives the question, instructions and a description of the marts. It either writes a query or declines a question that the data cannot answer.
3. Code checks the query: it may only read the marts, and known mistakes are refused.
4. ClickHouse runs the query as a read-only user, with limits on time, memory and rows.
5. The model writes an answer, and code compares its figures with the query results. A figure without support is sent back for correction, and an answer that still fails is not shown.
6. The page shows the answer with a chart or table where one fits, notes on matters such as border changes, and suggested follow-up questions.

**The central idea is that the model proposes and the code decides.** The model writes queries and sentences, but it does not control what it may read, how long it may run, or whether an unsupported figure reaches the visitor.

**Accuracy** is measured with 65 questions that have known answers or expected behaviour. Another 27 are kept apart, and the agent is not adjusted to pass them. Occasional mistakes still happen, so important figures should be checked.

## Security and operation

- **Public access:** only the chat page is public, through a Cloudflare tunnel that needs no open port on the network. The tunnel cannot reach the databases or Dagster directly.
- **Local access:** the databases and Dagster accept connections only from the computer itself.
- **Limits:** 10 questions a minute per visitor, 1,000 a day in total, and 4 at the same time.
- **Question log:** questions, answers and queries are kept for 90 days, without names or addresses.

## Current limits

- The site is online only while the computer is awake and Docker is running.
- The latest trade years are incomplete until countries report.
- Answers depend on DeepSeek being available.

## Technology

Python, PostgreSQL, ClickHouse, dbt, Dagster, FastAPI, React, TypeScript, DeepSeek, Docker and Cloudflare Tunnel.
