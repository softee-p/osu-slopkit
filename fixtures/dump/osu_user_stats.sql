-- MySQL dump 10.13  Distrib 8.0 (synthetic osu-toolkit fixture)
--
-- Table structure for table `osu_user_stats`
--

/*!40101 SET @saved_cs_client     = @@character_set_client */;
DROP TABLE IF EXISTS `osu_user_stats`;
CREATE TABLE `osu_user_stats` (
  `user_id` int unsigned NOT NULL,
  `count300` int NOT NULL DEFAULT '0',
  `count100` int NOT NULL DEFAULT '0',
  `rank_score` float unsigned NOT NULL,
  `rank_score_index` int unsigned NOT NULL,
  `accuracy_new` float unsigned NOT NULL,
  `playcount` mediumint NOT NULL,
  `country_acronym` char(2) NOT NULL DEFAULT '',
  `level` float unsigned NOT NULL DEFAULT '0',
  PRIMARY KEY (`user_id`),
  KEY `idx_count300` (`count300`,`user_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci ROW_FORMAT=COMPRESSED;

LOCK TABLES `osu_user_stats` WRITE;
/*!40000 ALTER TABLE `osu_user_stats` DISABLE KEYS */;
INSERT INTO `osu_user_stats` VALUES (6,760330,62045,1310.8,1,99.1543,25830,'BR',88.178),(7,460822,65680,1298.46,2,92.9953,33041,'KR',51.159),(5,674776,9563,877.99,3,92.1819,15826,'US',46.543),(4,321852,1494,783.83,4,97.4118,39531,'JP',95.904),(3,361242,81868,460.02,5,92.3269,21241,'DE',96.378),(2,279500,26551,242.41,6,97.6047,22721,'GR',62.141);
/*!40000 ALTER TABLE `osu_user_stats` ENABLE KEYS */;
UNLOCK TABLES;
# trailing hash comment
