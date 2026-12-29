import java.util.*;

class Solution {
    public String solution(String text) {
        StringBuilder out = new StringBuilder();
        int start = 0;
        while (start < text.length()) {
            int end = start;
            while (end < text.length() && text.charAt(end) == text.charAt(start)) {
                end++;
            }
            int length = end - start;
            if (length >= 3) {
                out.append(text.charAt(start)).append(length);
            } else {
                out.append(text, start, end);
            }
            start = end;
        }
        return out.toString();
    }
}
