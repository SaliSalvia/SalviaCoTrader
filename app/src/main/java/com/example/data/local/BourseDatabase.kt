package com.example.data.local

import android.content.Context
import androidx.room.Dao
import androidx.room.Database
import androidx.room.Entity
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.PrimaryKey
import androidx.room.Query
import androidx.room.Room
import androidx.room.RoomDatabase
import kotlinx.coroutines.flow.Flow

@Entity(tableName = "portfolio_lots")
data class PortfolioLotEntity(
    @PrimaryKey(autoGenerate = true) val id: Long = 0,
    val insCode: String,
    val ticker: String,
    val companyName: String,
    val quantity: Long,
    val buyPriceRial: Long,
    val feePaidRial: Long,
    val buyDateEpoch: Long,
    val notes: String = "",
    val isActive: Boolean = true
)

@Dao
interface PortfolioLotDao {
    @Query("SELECT * FROM portfolio_lots WHERE isActive = 1 ORDER BY buyDateEpoch DESC")
    fun observeActiveLots(): Flow<List<PortfolioLotEntity>>

    @Query("SELECT COUNT(*) FROM portfolio_lots")
    suspend fun getTotalCount(): Int

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertLot(lot: PortfolioLotEntity): Long

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertAll(lots: List<PortfolioLotEntity>)

    @Query("DELETE FROM portfolio_lots WHERE id = :id")
    suspend fun deleteLotById(id: Long)

    @Query("DELETE FROM portfolio_lots WHERE insCode = :insCode")
    suspend fun deleteLotsByInsCode(insCode: String)
}

@Database(
    entities = [PortfolioLotEntity::class],
    version = 1,
    exportSchema = false
)
abstract class BourseDatabase : RoomDatabase() {
    abstract fun portfolioLotDao(): PortfolioLotDao

    companion object {
        @Volatile
        private var INSTANCE: BourseDatabase? = null

        fun getInstance(context: Context): BourseDatabase {
            return INSTANCE ?: synchronized(this) {
                INSTANCE ?: Room.databaseBuilder(
                    context.applicationContext,
                    BourseDatabase::class.java,
                    "bourse_intelligence.db"
                ).build().also { INSTANCE = it }
            }
        }
    }
}
