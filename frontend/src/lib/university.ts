export type Campus = {
  id: number;
  name: string;
  state: string;
  history: number[][];
  forecast: number[][];
  test: number[][];
};

const measures = [
  { pattern: /\b(?:students?(?: enrol(?:l)?ment)?|enrol(?:l)?ment)\b/, label: 'fall enrollment' },
  {
    pattern: /\b(?:full time )?(?:instructional )?faculty(?: members?)?\b/,
    label: 'full-time instructional faculty with faculty status',
  },
  {
    pattern: /\b(?:full time )?(?:non instructional )?staff(?: members?)?\b/,
    label: 'full-time non-instructional staff',
  },
];
const count = (value: number) => value.toLocaleString('en-US');

/** Answer only from the selected campus's displayed series. Test predictions are never observations. */
export function answerCampus(
  campus: Campus,
  start: number,
  question: string,
  activeMetric: number,
  previousYear?: number,
): { text: string; metric?: number; year?: number } {
  const last = start + campus.history.length - 1;
  const end = last + campus.forecast.length;
  const help = {
    text:
      'Ask about students, faculty or staff at the selected campus. Try “How many students in ' +
      last +
      '?”',
  };
  const q = question
    .trim()
    .toLowerCase()
    .replace(/[-–—]/g, ' ')
    .replace(/[.?!]+$/, '')
    .replace(/\s+/g, ' ');
  const selected = measures.filter(({ pattern }) => pattern.test(q));
  if (selected.length > 1) return { text: 'Choose one measure at a time — students, faculty or staff.' };
  const metric = selected.length ? measures.indexOf(selected[0]) : activeMetric;
  if (!measures[metric]) return help;
  const { pattern, label } = measures[metric];
  const years = (q.match(/\b\d{4}\b/g) ?? []).map(Number);
  const forecast = /\b(?:forecast|predict|project)(?:s|ed|ion|ions)?\b/.test(q);
  const followup = /^(?:what|how) about\b/.test(q);
  const change =
    /\b(?:change[ds]?|growth|grew|increase[ds]?|decrease[ds]?|compare|difference|vs|between|from)\b/.test(
      q,
    );
  // Reject unknown qualifiers (for example part-time, salaries or a different campus).
  const remainder = q
    .replace(pattern, '')
    .replace(/\b\d{4}\b/g, '')
    .trim();
  const allowed =
    /^(?:how|many|much|what|about|did|does|will|do|is|are|was|were|be|there|have|we|the|our|this|campus|university|at|for|of|in|to|by|fall|and|year|latest|reported|count|number|total|headcount|show|me|please|enrolled|change[ds]?|growth|grew|increase[ds]?|decrease[ds]?|compare|difference|vs|from|between|forecast[s]?|predict(?:ed|ions?)?|project(?:ed|ions?)?)$/;
  if (!q || (remainder && !remainder.split(/\s+/).every((word) => allowed.test(word)))) return help;
  if (!selected.length && !years.length && !forecast) return help;
  if (
    years.length > 2 ||
    (change && years.length !== 2) ||
    (years.length === 2 && years[0] === years[1])
  )
    return { text: 'Give two different years for a comparison, or ask for a single count.' };
  const year = years.at(-1) ?? (forecast ? last + 1 : followup ? (previousYear ?? last) : last);
  if ([...years, year].some((y) => y < start || y > end))
    return {
      text:
        'Reported years are ' + start + '–' + last + '. Forecasts cover ' + (last + 1) + '–' + end + '.',
    };
  if (forecast && year <= last)
    return {
      text: 'That year has a reported count. Ask for a forecast from ' + (last + 1) + ' to ' + end + '.',
    };

  const series = [...campus.history, ...campus.forecast];
  const value = (y: number) => series[y - start]?.[metric];
  const describe = (y: number) =>
    count(value(y)) + ' in ' + y + (y > last ? ' (forecast)' : ' (reported)');
  const first = years[0] ?? year;
  if (![value(first), value(year)].every((n) => Number.isFinite(n) && n >= 0))
    return { text: 'This campus has no count for one of the selected years.' };

  const prefix = campus.name + ' · ' + label + ' — ';
  if (first === year) return { text: prefix + describe(year) + '.', metric, year };
  const delta = value(year) - value(first);
  const direction = delta > 0 ? 'up ' : 'down ';
  const percent = value(first) ? ' (' + Math.abs((100 * delta) / value(first)).toFixed(1) + '%)' : '';
  const difference = delta === 0 ? 'unchanged' : direction + count(Math.abs(delta)) + percent;
  return {
    text: prefix + describe(first) + ' to ' + describe(year) + ', ' + difference + '.',
    metric,
    year,
  };
}
