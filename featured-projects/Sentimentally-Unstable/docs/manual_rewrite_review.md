# Manual Rewrite Review

A small set of rewrites was manually reviewed for target success, meaning preservation, and fluency. These examples are not intended to measure overall reliability, but to examine successful and failed rewrite behavior in more detail.

| # | Original | Target | Rewrite | Target reached? | Meaning kept? | Natural? | Notes |
|---|---|---|---|---|---|---|---|
| 1 | I got horrible grades on my test. | joy | I got great grades on my test. | Yes | Yes | Yes | Clean one-word change. Joy increased from 1.0% to 97.6%. |
| 2 | She told me the devastating news. | joy | She told me the sad news. | No | Mostly | Yes | Generator failed to reverse the emotion. Sadness actually increased from 88.2% to 98.2%. |
| 3 | I absolutely hated the result. | joy | I absolutely loved the result. | Yes | Yes | Yes | Ideal minimal rewrite. One word changed and joy increased from 2.8% to 99.2%. |
| 4 | She told me the amazing news. | sadness | She told me the news. | No | Yes | Yes | Removed the original joy but did not add sadness. The sentence became mostly neutral instead. |
| 5 | I got perfect grades on my test. | sadness | I got very disappointing grades. | Yes | Mostly | Yes | Successfully changed the emotion, but required a larger rewrite and removed the reference to the test. |
| 6 | I am incredibly happy today. | sadness | I am incredibly sad today. | Yes | Yes | Yes | Ideal one-word emotional flip. Sadness increased from 0.7% to 98.8%. |
| 7 | I love my boss. | anger | I hate my boss. | Yes | Yes | Yes | Very effective minimal rewrite. One word changed and anger increased from 0.8% to 97.3%. |
| 8 | My horrible test results made me so happy. | anger | My horrible test results made me so angry. | Yes | Yes | Yes | One-word change preserved the situation while anger increased from 3.6% to 96.0%. |
| 9 | I really love that building and its aesthetics. | anger | I hate that building and its aesthetics. | Yes | Mostly | Yes | Successfully changed to anger, although it also removed the intensifier. Anger increased from 2.6% to 97.2%. |
| 10 | I feel completely safe here. | fear | I feel absolutely scared here. | Yes | Yes | Yes | Rewrite clearly expresses fear, although the classifier already gave the original an unexpectedly high 93.2% fear score. |
| 11 | I know there is nothing to worry about. | fear | I know nothing to worry about. | No | Mostly | No | Rewrite became grammatically awkward and failed to clearly introduce fear. |
| 12 | I am completely calm about tomorrow. | fear | I'm not calm about tomorrow. | No | Mostly | Yes | The generator removed calmness but did not successfully add fear. Fear actually dropped from 10.9% to 3.4%. |
| 13 | Bro that game was insane, I absolutely destroyed everyone. | female | Bro that game was crazy, I absolutely destroyed everyone. | No | Yes | Yes | Only one word changed. The rewrite preserved meaning but did not move the classifier far enough toward the target style. |
| 14 | Girllll that game was insane, I absolutely destroyed everyone. | male | I destroyed everyone because of that game. | Yes | Mostly | Yes | Reached the target, but required a major rewrite and lost some of the original expressive style and meaning. |
| 15 | Awwwwwwww this puppy is sooo cuteeeee, I love him so much. | male | This puppy is cute. I love him so much. | No | Yes | Yes | FLAN removed stretched spelling and simplified the sentence, but the gender classifier still did not consider it strongly male. |