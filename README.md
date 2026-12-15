# 966_Final

This project aims to infer hidden roles for Blood on the Clocktower (BOTC): Troubling Brewing using a Bayesian Model specifically. Intended to generalize to other editions of BOTC as well. 

# Data
There are 20 human-recorded games annotated manually from published videos, thus it varies in different game size, role assignment, and Player Expertise. (Future implementation may include how knowing the expertise of the player affects inferring roles)
All data are in the data folder: seprated as public log and answer key. A botc_recorder is used to standardize the format of events and information. (Right now only Supplement Troubling Brewing, may be edited for more editions later) Games_01 and Game_02 were made when botc_recorder hadn't been built yet; thus, there are 3 versions: the original one, the transformed one with some issues, and revised ones.

# Game setup
roles.py and setup.py are made for the basic setup of the game. roles_feature.py is intended to categorize roles into continuous information roles, one-time information roles, and function role. A real player acts differently when they have different abilities. e.g., a player with a continuous information role wants to live longer to get more information to find out Demon, while evil player wants to find and kill this player earlier. Thus, the player tends to disguise as other roles, and other good player tends to disguised as continuous information role to cheat evil player. Unfortunately, at the deadline for paper submission, this idea has not been implemented yet. 

# Extract Data
records.py extracts the public log and answer from the game history. vote_annotation.py and report_annotation.py add additional labels for analysis in vote behavior and informations.


# Bayesian Likelihood model
Inside of Likelihood.py, there are multiple actions considered may be useful to identify player's alignment and exact tole.
Claim (Direct claim only, not report claim), Vote, Nomination, Report / Report fidelity are implemented.

Claim model has a weight to favor a later claim over the initial claim, as observed in a real game. A last-claim showing that a good player has a high probability of stating the true role they think they are in the last direct claim is derived from this, which increases the accuracy of inferring roles. 

The vote model doesn't work well, which is reasonable. Since one role in this edition gets information only after a player is executed, good players also intend to execute someone during the day. The reason to research this is because vote won't lie, it's the true information you can trust. But, real evil players also derived a strategy based on this fact. E.g., a minio, known as such to all good players, casts a vote for the Demon player. This strategy carries significant risk and is therefore rarely employed. While the "Demon succession" mechanic in *Trouble Brewing* provides some room for such a tactic, its effectiveness is diminished; in fact, it might even tip off the good players that the Demon has passed on their role. 

The nominate model is intended to find some evil actions, like saving evil players from execution by nominating others. Right now, it doesn't work well, but it may be used as additional evidence in the future once the inferring system is completed.


