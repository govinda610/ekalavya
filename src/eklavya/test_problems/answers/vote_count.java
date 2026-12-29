import java.util.*;

class Solution {
    public String solution(String[] votes) {
        Map<String, Integer> counts = new HashMap<>();
        String leader = "";
        int most = 0;
        for (String name : votes) {
            int count = counts.merge(name, 1, Integer::sum);
            if (count > most) {
                most = count;
                leader = name;
            }
        }
        return leader;
    }
}
