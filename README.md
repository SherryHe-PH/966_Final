# 966_Final

This project aims to infer hidden roles for Blood on the Clocktower (BOTC): Troubling Brewing using a Bayesian Model specifically. Intended to generalize to other editions of BOTC as well. 

There are 20 human-recorded games annotated manually from published videos, thus it varies in different game size, role assignment, and Player Expertise. (Future implementation may include how knowing the expertise of the player affects inferring roles)
All data are in the data folder: seprated as public log and answer key. A botc_recorder is used to standardize the format of events and information. (Right now only supplement Troubling Brewing, may be edited for more editions later) Games_01 and Game_02 were made when botc_recorder hadn't been built yet; thus, there are 3 versions: the original one, the transformed one with some issues, and revised ones.


