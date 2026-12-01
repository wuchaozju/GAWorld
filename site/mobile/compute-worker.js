/* HBE synthetic routine v1. All time, priors and random draws come from the server. */
"use strict";
function solveRoutine(input) {
  const { agent, rules, routes } = input;
  const day = Math.floor(input.now / 86400),
    time = input.now % 86400;
  const work = agent.occupation === "worker" && input.workdays.includes(day % 7);
  const wake = agent.wake_s,
    careEnd = wake + rules.personal_care_s;
  const breakfastEnd = careEnd + rules.breakfast_s;
  let target = agent.home_id,
    activity,
    end;
  if (time < wake) [activity, end] = ["sleep", wake];
  else if (time < careEnd) [activity, end] = ["personal_care", careEnd];
  else if (time < breakfastEnd) [activity, end] = ["meal", breakfastEnd];
  else if (time >= rules.sleep_start_s) [activity, end] = ["sleep", 86400 + wake];
  else if (time >= rules.lunch_start_s && time < rules.lunch_end_s) {
    if (work && agent.location_id === "work") target = "work";
    [activity, end] = ["meal", rules.lunch_end_s];
  } else if (time >= rules.dinner_start_s && time < rules.dinner_end_s) {
    [activity, end] = ["meal", rules.dinner_end_s];
  } else if (work && time >= rules.work_start_s && time < rules.work_end_s) {
    target = "work";
    [activity, end] = ["work_or_study", time < rules.lunch_start_s ? rules.lunch_start_s : rules.work_end_s];
  } else if (agent.care_obligation && time >= rules.care_start_s && time < rules.dinner_start_s) {
    [activity, end] = ["care", rules.dinner_start_s];
  } else {
    activity = input.flex;
    end = Math.min(
      ...[
        wake,
        careEnd,
        breakfastEnd,
        rules.work_start_s,
        rules.lunch_start_s,
        rules.lunch_end_s,
        rules.work_end_s,
        rules.care_start_s,
        rules.dinner_start_s,
        rules.dinner_end_s,
        rules.sleep_start_s,
        86400,
        time + input.flex_seconds,
      ].filter((t) => t > time),
    );
  }
  if (target === agent.location_id)
    return { activity, location_id: target, duration_s: end - time, route_id: null };
  const choices = routes.filter((edge) => edge.open && edge.to_id === target);
  const score = (edge) => edge.duration_s - 120 * edge.score;
  choices.sort(
    (a, b) => score(a) - score(b) || a.fare_minor - b.fare_minor || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0),
  );
  if (!choices.length) return { error: "NO_FEASIBLE_ACTION" };
  return {
    activity: "commute",
    location_id: target,
    duration_s: choices[0].duration_s,
    route_id: choices[0].id,
  };
}
if (typeof module !== "undefined") module.exports = solveRoutine;
else
  self.onmessage = ({ data }) =>
    self.postMessage(
      data.map(({ id, revision, lease, packet }) => ({
        id,
        revision,
        lease,
        result: solveRoutine(packet),
      })),
    );
