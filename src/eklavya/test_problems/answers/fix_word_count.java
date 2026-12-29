import java.util.*;

class Solution {
    public int solution(String line) {
        Set<String> words = new HashSet<>();
        for (String word : line.toLowerCase().split(" ")) {
            int end = word.length();
            while (end > 0 && ".,!?".indexOf(word.charAt(end - 1)) >= 0) {
                end--;
            }
            if (end > 0) {
                words.add(word.substring(0, end));
            }
        }
        return words.size();
    }
}
