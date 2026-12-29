import java.util.*;

class Solution {
    public String[] solution(String[] log, int limit) {
        Map<String, Deque<Integer>> recent = new HashMap<>();
        Set<String> fast = new TreeSet<>();
        for (String line : log) {
            String[] parts = line.split(" ");
            int time = Integer.parseInt(parts[0]);
            Deque<Integer> times = recent.computeIfAbsent(parts[1], user -> new ArrayDeque<>());
            times.addLast(time);
            while (times.peekFirst() <= time - 60) {
                times.pollFirst();
            }
            if (times.size() > limit) {
                fast.add(parts[1]);
            }
        }
        return fast.toArray(new String[0]);
    }
}
