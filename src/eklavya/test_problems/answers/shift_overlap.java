import java.util.*;

class Solution {
    public int[] solution(int[][] shifts, int need) {
        List<Integer> tooShort = new ArrayList<>();
        for (int i = 0; i + 1 < shifts.length; i++) {
            int shared = Math.min(shifts[i][1], shifts[i + 1][1]) - Math.max(shifts[i][0], shifts[i + 1][0]);
            if (shared < need) {
                tooShort.add(i);
            }
        }
        return tooShort.stream().mapToInt(Integer::intValue).toArray();
    }
}
