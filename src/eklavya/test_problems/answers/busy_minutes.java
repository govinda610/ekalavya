import java.util.*;

class Solution {
    public int solution(int[][] meetings) {
        int[][] byStart = meetings.clone();
        Arrays.sort(byStart, (a, b) -> Integer.compare(a[0], b[0]));
        int total = 0;
        int covered = 0;
        for (int[] meeting : byStart) {
            total += Math.max(0, meeting[1] - Math.max(meeting[0], covered));
            covered = Math.max(covered, meeting[1]);
        }
        return total;
    }
}
