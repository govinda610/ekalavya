import java.util.*;

class Solution {
    public int solution(String line) {
        Set<String> words = new HashSet<>();
        for (String word : line.split(" ")) {
            words.add(word);
            word = word.toLowerCase().replaceAll("[.]$", "");
        }
        return words.size();
    }
}
