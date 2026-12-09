-- MySQL dump 10.13  Distrib 8.0 (synthetic osu-toolkit fixture)
--
-- Table structure for table `osu_beatmapsets`
--

/*!40101 SET @saved_cs_client     = @@character_set_client */;
DROP TABLE IF EXISTS `osu_beatmapsets`;
CREATE TABLE `osu_beatmapsets` (
  `beatmapset_id` mediumint unsigned NOT NULL AUTO_INCREMENT,
  `user_id` int unsigned NOT NULL DEFAULT '0',
  `artist` varchar(80) NOT NULL DEFAULT '',
  `title` varchar(80) NOT NULL DEFAULT '',
  `creator` varchar(80) NOT NULL DEFAULT '',
  `source` varchar(200) DEFAULT NULL,
  `tags` varchar(1000) NOT NULL DEFAULT '',
  `bpm` float NOT NULL DEFAULT '60',
  `approved` tinyint NOT NULL DEFAULT '0',
  `play_count` int unsigned NOT NULL DEFAULT '0',
  `submit_date` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`beatmapset_id`),
  KEY `idx_user_id` (`user_id`,`beatmapset_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci ROW_FORMAT=COMPRESSED;

LOCK TABLES `osu_beatmapsets` WRITE;
/*!40000 ALTER TABLE `osu_beatmapsets` DISABLE KEYS */;
INSERT INTO `osu_beatmapsets` VALUES (100,2,'Fixture Ensemble','Practice Loop','mapper_alpha',NULL,'synthetic fixture',174.0,1,2571,'2024-01-01 12:00:00'),(101,3,'Null Pointer Choir','Night Shift (Extended)','mapper_beta',NULL,'synthetic fixture',120.0,1,1128,'2024-01-02 12:00:00'),(102,4,'O\'Brien & the Escapes','It\'s Fine','mapper_gamma',NULL,'synthetic fixture',174.0,1,5837,'2024-01-03 12:00:00'),(103,5,'Back\\slash Unit','Path C:\\Songs','mapper_delta','fixture source\nline two','synthetic fixture',150.0,1,7153,'2024-01-04 12:00:00'),(104,2,'Ångström Collective','Lumière','mapper_alpha',NULL,'synthetic fixture',180.0,1,2759,'2024-01-05 12:00:00'),(105,3,'Semi;colon Society','Stop; Go','mapper_beta',NULL,'synthetic fixture',150.0,1,8999,'2024-01-06 12:00:00');
INSERT INTO `osu_beatmapsets` VALUES (106,4,'The Metronomes','Four on the Floor','mapper_gamma',NULL,'synthetic fixture',222.0,1,5826,'2024-01-07 12:00:00'),(107,5,'Quiet Hours','Low Tide','mapper_delta',NULL,'synthetic fixture',150.0,1,7724,'2024-01-08 12:00:00'),(108,2,'Delta Time','Frame Pacing','mapper_alpha',NULL,'synthetic fixture',200.0,1,2242,'2024-01-09 12:00:00'),(109,3,'Offset Club','Late by 5ms','mapper_beta',NULL,'synthetic fixture',200.0,4,4157,'2024-01-01 12:00:00'),(110,4,'Hit Window','Great Timing','mapper_gamma',NULL,'synthetic fixture',174.0,4,7002,'2024-01-02 12:00:00'),(111,5,'Slider Tick','Repeat Arrow','mapper_delta',NULL,'synthetic fixture',150.0,4,7068,'2024-01-03 12:00:00');
/*!40000 ALTER TABLE `osu_beatmapsets` ENABLE KEYS */;
UNLOCK TABLES;
# trailing hash comment
