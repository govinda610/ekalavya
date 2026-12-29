import java.util.*;

class Solution {
    public int[] solution(int[] levels, int k) {
        int[] loudest = new int[levels.length - k + 1];
        Deque<Integer> falling = new ArrayDeque<>();   // positions of falling levels
        for (int i = 0; i < levels.length; i++) {
            while (!falling.isEmpty() && levels[falling.peekLast()] <= levels[i]) {
                falling.pollLast();
            }
            falling.addLast(i);
            if (falling.peekFirst() == i - k) {
                falling.pollFirst();
            }
            if (i >= k - 1) {
                loudest[i - k + 1] = levels[falling.peekFirst()];
            }
        }
        return loudest;
    }
}
