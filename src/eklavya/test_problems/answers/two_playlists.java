import java.util.*;

class Solution {
    public String[] solution(String[] first, String[] second) {
        Set<String> playlist = new LinkedHashSet<>();
        for (int i = 0; i < Math.max(first.length, second.length); i++) {
            if (i < first.length) playlist.add(first[i]);
            if (i < second.length) playlist.add(second[i]);
        }
        return playlist.toArray(new String[0]);
    }
}
