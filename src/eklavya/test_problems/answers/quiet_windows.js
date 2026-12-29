function solution(log, limit) {
    const users = new Map(); // name -> { times, head }
    const fast = new Set();
    for (const line of log) {
        const [second, name] = line.split(" ");
        const now = Number(second);
        if (!users.has(name)) users.set(name, { times: [], head: 0 });
        const user = users.get(name);
        user.times.push(now);
        while (user.times[user.head] <= now - 60) user.head++;
        if (user.times.length - user.head > limit) fast.add(name);
    }
    // Small letters only, so the default text sort is alphabetical.
    return [...fast].sort();
}
