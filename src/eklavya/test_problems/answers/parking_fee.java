import java.util.*;

class Solution {
    public long solution(int minutes, int rate, int cap) {
        if (minutes <= 15) {
            return 0;
        }
        long days = minutes / 1440;
        int blocks = (minutes % 1440 + 29) / 30;
        return days * Math.min(cap, 48L * rate) + Math.min(cap, (long) blocks * rate);
    }
}
