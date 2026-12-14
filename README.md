# 966_Final

This project aims to infer hidden roles for Blood on the Clocktower (BOTC): Troubling Brewing using a Bayesian Model specifically. Intended to generalize to other editions of BOTC as well. 

# Data
There are 20 human-recorded games annotated manually from published videos, thus it varies in different game size, role assignment, and Player Expertise. (Future implementation may include how knowing the expertise of the player affects inferring roles)
All data are in the data folder: seprated as public log and answer key. A botc_recorder is used to standardize the format of events and information. (Right now only supplement Troubling Brewing, may be edited for more editions later) Games_01 and Game_02 were made when botc_recorder hadn't been built yet; thus, there are 3 versions: the original one, the transformed one with some issues, and revised ones.

# Game setup
roles.py and setup.py are made for the basic setup of the game. roles_feature.py is intended to categorize roles into continuous information role, one-time information role, and function role. As real player acts differently when they have different abilities. e.g., a player with a continuous information role wants to live longer to get more information to find out Demon, while evil player wants to find and kill this player earlier. Thus, the player tends to disguise as other roles, and other good player tends to disguised as continuous information role to cheat evil player. Unfortunately, at the deadline of paper submission, this idea is not implemented yet. 

# Extract Data
records.py extracts the public log and answer from the game history. vote_annotation.py and report_annotation.py add additional labels for analysis in vote behavior and informations.

