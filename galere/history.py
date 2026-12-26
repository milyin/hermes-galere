"""One searchable entry per run or skipped occurrence, never one per event."""

from .store import Error

# Only skips need a join to events. An actual execution has the outcome in
# runs, even if its schedule has since been edited, renamed or removed.
ROWS = """
WITH skips AS (
    SELECT project, json_extract(details,'$.job') job, json_extract(details,'$.due') due,
           json_extract(details,'$.worker') worker, json_extract(details,'$.trigger') cause,
           json_extract(details,'$._log') diagnostic
    FROM events WHERE kind='schedule.skipped' AND (?1='' OR project IN (?1, ''))
),
entries AS (
    SELECT r.id, r.project, r.start AS at, r.finish, r.due, r.card, r.job, r.worker, r.kind, r.purpose,
        r.state,r.result,r.message reason,
        c.name card_name, coalesce(c.title,t.title) title, c.source, t.id topic,
        json_extract(r.config,'$.pipeline') pipeline,
        json_extract(r.config,'$.step') step,
        coalesce(json_extract(r.config,'$.definition'),json_extract(r.config,'$.assignment'),
                 json_extract(r.config,'$.template_file')) operation,
        CASE WHEN r.purpose='dialogue' THEN 'dialogue'
             WHEN r.card IS NOT NULL THEN 'card'
             WHEN r.job IN ('triage-repair','triage-technician') AND r.project='' THEN 'incident'
             ELSE coalesce(json_extract(r.config,'$.trigger'),'job') END cause,
        EXISTS(SELECT 1 FROM completions WHERE request=r.request) AS awaiting_collection,
        NULL log_id, NULL log_action, r.id cursor
    FROM runs r LEFT JOIN cards c ON c.id=r.card
    LEFT JOIN forum_topics t ON t.id=json_extract(r.config,'$.topic')
    WHERE (?1='' OR r.project IN (?1, '')) AND (?1='' OR json_extract(r.config,'$.template_project') IS NULL OR
        json_extract(r.config,'$.template_project')=?1)
    UNION ALL
    SELECT NULL, o.project, o.at, NULL, o.at, NULL, o.job, s.worker, NULL, NULL,
           'skipped', NULL, o.reason, NULL, NULL, NULL, NULL, NULL, NULL, NULL, coalesce(s.cause,'job'), 0,
           json_extract(d.settings,'$.id'), json_extract(d.settings,'$.action'), 'skip-'||o.rowid
    FROM occurrences o LEFT JOIN skips s ON s.project=o.project AND s.job=o.job AND s.due=o.at
    LEFT JOIN options d ON d.name=s.diagnostic
    WHERE (?1='' OR o.project IN (?1, '')) AND o.outcome='skipped' AND o.run IS NULL
)
SELECT * FROM entries
"""


def search(tx, data):
    project = data["project"]
    if project != "":
        tx.project(project)
    conditions = []
    params = [project]
    for field in ("worker", "job", "cause", "state", "result", "query", "scope"):
        value = data.get(field, "")
        if not isinstance(value, str) or len(value) > 200:
            raise Error("Use short text for the run filters.")
        value = value.strip()
        if not value:
            continue
        if field == "scope":
            if value not in ("project", "installation"):
                raise Error("Choose project or installation runs.")
            if value == "project":
                conditions.append("project!=''")
            else:
                conditions.append("project=''")
        elif field == "query":
            fields = (
                "id",
                "card",
                "card_name",
                "worker",
                "title",
                "source",
                "job",
                "cause",
                "pipeline",
                "step",
                "operation",
                "result",
                "reason",
                "state",
            )
            conditions.append(
                "instr(lower(" + "||' '||".join(f"coalesce({f},'')" for f in fields) + "),lower(?))>0"
            )
            params.append(value)
        elif field == "state" and value == "active":
            conditions.append("finish IS NULL AND state!='skipped'")
        else:
            conditions.append(field + "=?")
            params.append(value)
    since = data.get("since", 0)
    if type(since) not in (int, float) or not 0 <= since <= 1e12:
        raise Error("Use a timestamp in seconds for the start of the run history.")
    if since:
        conditions.append("at>=?")
        params.append(since)
    before = data.get("before")
    if before is not None:
        if (
            not isinstance(before, list)
            or len(before) != 2
            or type(before[0]) not in (float, int)
            or not 0 <= before[0] <= 1e12
            or not isinstance(before[1], str)
        ):
            raise Error("Pass the run cursor returned by the previous page.")
        conditions.append("(at,cursor)<(?,?)")
        params.extend(before)
    limit = data.get("limit", 80)
    if type(limit) is not int or not 1 <= limit <= 500:
        raise Error("Choose between 1 and 500 runs per page.")
    where = (" WHERE " + " AND ".join(conditions)) if conditions else ""
    rows = tx.all(ROWS + where + " ORDER BY at DESC,cursor DESC LIMIT ?", *params, limit + 1)
    more = [rows[limit - 1]["at"], rows[limit - 1]["cursor"]] if len(rows) > limit else None
    return {"rows": rows[:limit], "before": more}
